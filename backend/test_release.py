"""Run only against a disposable local PostgreSQL instance. No shared tables are edited."""

import hashlib
import hmac
import json
import os
import time
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import channel
from database.connection import get_db
from fastapi.testclient import TestClient
from models import Conversation, InventoryMovement, Order, Product, Profile
from models.base import Base
from release import app
from routers.me import get_supabase_user
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


@unittest.skipUnless(
    os.getenv("ORDERSPEAK_TEST_URL"),
    "Set ORDERSPEAK_TEST_URL for disposable PostgreSQL",
)
class ReleaseTests(unittest.TestCase):
    def setUp(self):
        url = make_url(os.environ["ORDERSPEAK_TEST_URL"])
        if url.host not in ("localhost", "127.0.0.1") or url.query:
            raise RuntimeError("Use a disposable loopback test database.")
        name = "test_" + uuid.uuid4().hex
        self.engine = create_engine(
            url, connect_args={"options": f"-c search_path={name}"}
        )
        self.engine = self.engine.execution_options(
            schema_translate_map={"orderspeak_private": name}
        )
        self.factory = sessionmaker(
            self.engine, autoflush=False, expire_on_commit=False
        )
        with self.engine.begin() as conn:
            conn.execute(text("CREATE SCHEMA " + name))
            Base.metadata.create_all(conn)
            channel.Private.metadata.create_all(conn)

        def cleanup():
            app.dependency_overrides.clear()
            self.client.close()
            with self.engine.begin() as conn:
                conn.execute(text(f"DROP SCHEMA {name} CASCADE"))
            self.engine.dispose()

        self.client = TestClient(app)
        self.addCleanup(cleanup)
        self.manager, self.clerk, self.retailer, self.other, self.cid = [
            uuid.uuid4() for i in range(5)
        ]
        with self.factory.begin() as db:
            db.add_all(
                [
                    Profile(id=i, name=r, role=r)
                    for i, r in [
                        (self.manager, "manager"),
                        (self.clerk, "clerk"),
                        (self.retailer, "retailer"),
                        (self.other, "retailer"),
                    ]
                ]
            )
            db.flush()
            db.add(Conversation(id=self.cid, retailer_id=self.retailer))

        def session():
            with self.factory() as db:
                yield db

        app.dependency_overrides[get_db] = session

    def login(self, who):
        app.dependency_overrides[get_supabase_user] = lambda: dict(
            id=str(who), email="test@example.invalid"
        )

    def upload(self, blob):
        return self.client.post(
            "/api/v1/products/import",
            files={"file": ("products.csv", blob, "text/csv")},
        )

    def test_auth(self):
        for path in ["orders", "products", "customers", "dashboard/summary"]:
            self.assertEqual(self.client.get("/api/v1/" + path).status_code, 401)
        self.login(self.retailer)
        self.assertEqual(self.client.get("/api/v1/orders").status_code, 403)
        self.login(self.clerk)
        self.assertEqual(self.upload(b"a").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/me").json()["role"], "order_clerk")
        self.assertEqual(
            self.client.post(
                "/api/v1/orders/" + str(self.cid) + "/confirm"
            ).status_code,
            404,
        )

    @unittest.skipUnless(
        os.getenv("ORDERSPEAK_TEST_CSV"), "Provide original OrderSpeak CSV"
    )
    def test_catalogue(self):
        self.login(self.manager)
        data = Path(os.environ["ORDERSPEAK_TEST_CSV"]).read_bytes()
        response = self.upload(data)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["createdCount"], 250)
        self.assertEqual(self.upload(data).json()["updatedCount"], 250)
        res = self.client.get("/api/v1/products?search=Dalda&pageSize=1").json()
        self.assertEqual((res["total"], res["pageSize"], len(res["items"])), (2, 1, 1))
        sample = res["items"][0]
        self.assertEqual(sample["wholesaleCartonPrice"], 3459.9)
        self.assertEqual(self.client.get("/api/v1/customers").json()["total"], 2)
        self.assertEqual(
            self.client.patch(
                "/api/v1/products/" + sample["id"], json={"stockUnits": 0}
            ).json()["stockUnits"],
            0,
        )
        self.assertEqual(
            len(
                self.client.get("/api/v1/dashboard/summary").json()["lowStockProducts"]
            ),
            1,
        )
        self.assertEqual(self.client.get("/api/v1/orders").json()["total"], 0)
        self.assertEqual(
            self.client.patch(
                "/api/v1/products/" + sample["id"], json={"stockUnits": None}
            ).status_code,
            422,
        )

    def test_bad_import_is_atomic(self):
        self.login(self.manager)
        for value in ["-2", "0", "NaN", "1.002"]:
            data = f"sku,name,wholesale_unit_price\nA,Apple,1\nB,Banana,{value}"
            self.assertEqual(self.upload(data.encode()).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/products").json()["total"], 0)

    def seed(self):
        self.login(self.manager)
        with self.factory.begin() as db:
            db.add_all(
                [
                    Product(
                        name=name,
                        brand=brand,
                        pack_size=size,
                        sku=sku,
                        units_per_carton=n,
                        wholesale_unit_price=Decimal(amount) / n,
                        wholesale_carton_price=Decimal(amount),
                        available_units=inv,
                    )
                    for sku, name, brand, size, n, amount, inv in [
                        (
                            "A",
                            "Dalda Cooking Oil Standing Pouch 1 L",
                            "Dalda",
                            "1 L",
                            6,
                            "3516.90",
                            102,
                        ),
                        ("B", "Dalda Canola Oil 1 L", "Dalda", "1 L", 6, "3459.90", 54),
                        ("C", "Olper's Milk 1 L", "Olper's", "1 L", 12, "4012.80", 300),
                    ]
                ]
            )

    def retail(self, txt):
        from retail import receive

        with self.factory.begin() as db:
            return receive(db, self.cid, txt)

    def send_for_approval(self, oid):
        from retail import review

        with self.factory.begin() as db:
            return review(db, db.get(Order, oid, with_for_update=True))

    def stock(self, sku="A"):
        with self.factory() as db:
            return db.scalar(select(Product.available_units).where(Product.sku == sku))

    def test_clarification_and_invoice(self):
        from retail import reference

        self.seed()
        o, question = self.retail("2 cartons Dalda oil aur 2 cartons Olpers milk 1L")
        self.assertEqual(o.status, "needs_clarification")
        self.assertIn("Canola", question)
        draft, _ = self.retail("1")
        self.assertEqual(
            (draft.id, draft.status, draft.total), (o.id, "draft", Decimal("15059.40"))
        )
        self.assertEqual(self.stock(), 102)
        self.assertEqual(
            self.client.get(f"/api/v1/orders/{o.id}/invoice").status_code, 400
        )
        summary = self.send_for_approval(o.id)
        self.assertIn("15,059.40", summary)
        self.retail("yes")
        self.assertEqual(self.stock(), 102)
        confirmed, _ = self.retail("confirm " + reference(draft))
        self.assertEqual(confirmed.status, "confirmed")
        self.retail("confirm " + reference(draft))
        self.assertEqual((self.stock(), self.stock("C")), (90, 276))
        pdf = self.client.get(f"/api/v1/orders/{o.id}/invoice")
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        if os.environ.get("ORDERSPEAK_PDF_CHECK"):
            Path(os.environ["ORDERSPEAK_PDF_CHECK"]).write_bytes(pdf.content)
        for _ in range(2):
            self.assertEqual(
                self.client.post(f"/api/v1/orders/{o.id}/cancel").json()["status"],
                "cancelled",
            )
        self.assertEqual((self.stock(), self.stock("C")), (102, 300))
        self.assertEqual(
            self.client.get(f"/api/v1/orders/{o.id}/invoice").status_code, 400
        )

    def test_changed_quote(self):
        from retail import reference

        self.seed()
        o, _ = self.retail("دو کارٹن ڈالڈا ککنگ آئل ایک لیٹر")
        self.assertEqual(o.status, "draft")
        self.send_for_approval(o.id)
        stale = reference(o)
        with self.factory.begin() as db:
            product = db.scalar(select(Product).where(Product.sku == "A"))
            product.wholesale_carton_price = Decimal("3560.00")
            product.units_per_carton = 8
        updated, reply = self.retail("confirm " + stale)
        self.assertIn("changed", reply)
        self.assertEqual(
            (updated.status, self.stock(), updated.total), ("draft", 102, 7120)
        )
        self.send_for_approval(o.id)
        self.retail("confirm " + stale)
        self.assertEqual(self.stock(), 102)
        self.retail("confirm " + reference(updated))
        self.assertEqual(self.stock(), 86)

    def test_repeat_and_fulfil(self):
        from retail import reference

        self.seed()
        o, _ = self.retail(
            "do carton dalda cooking oil 1 litre aur teen bottles olpers doodh 1 L"
        )
        self.send_for_approval(o.id)
        self.retail("confirm " + reference(o))
        self.assertEqual(
            self.client.post(f"/api/v1/orders/{o.id}/fulfil").json()["status"],
            "fulfilled",
        )
        self.assertEqual(
            self.client.post(f"/api/v1/orders/{o.id}/cancel").status_code, 400
        )
        repeated, _ = self.retail("repeat last order, double oil")
        self.assertEqual(repeated.total, Decimal("15070.80"))
        self.assertEqual((self.stock(), self.stock("C")), (90, 297))
        self.assertEqual(repeated.source_order_id, o.id)

    def test_combined_stock(self):
        self.seed()
        o, _ = self.retail(
            "10 cartons dalda cooking oil and 8 cartons dalda cooking oil"
        )
        self.assertEqual(o.status, "needs_clarification")
        self.assertEqual(self.stock(), 102)
        self.assertIsNone(self.send_for_approval(o.id))

    def test_concurrent_confirmation(self):
        from concurrent.futures import ThreadPoolExecutor

        from retail import reference

        self.seed()
        order, _ = self.retail("1 carton dalda cooking oil")
        self.send_for_approval(order.id)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self.retail, ["confirm " + reference(order)] * 4))
        self.assertEqual(self.stock(), 96)
        with self.factory() as db:
            self.assertEqual(
                db.scalar(select(func.count()).select_from(InventoryMovement)), 1
            )

    def channel_setup(self):
        self.seed()
        env = patch.dict(
            os.environ,
            {
                "WHATSAPP_ENABLED": "true",
                "WHATSAPP_VERIFY_TOKEN": "test-only",
                "WHATSAPP_APP_SECRET": "test-only-signature",
                "WHATSAPP_PHONE_NUMBER_ID": "12",
                "WHATSAPP_BUSINESS_ACCOUNT_ID": "34",
                "WHATSAPP_RETAILER_CONTEXTS_JSON": json.dumps(
                    {
                        "15550101010": {
                            "conversation_id": str(self.cid),
                            "retailer_id": str(self.retailer),
                        }
                    }
                ),
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def inbound(self, mid, txt="", sender="15550101010", signature=True):
        message = {
            "from": sender,
            "id": mid,
            "timestamp": str(int(time.time())),
            "type": "text" if txt else "audio",
            "text": {"body": txt},
            "audio": {"id": "1555"},
        }
        data = json.dumps(
            {
                "object": "whatsapp_business_account",
                "entry": [
                    {
                        "id": "34",
                        "changes": [
                            {
                                "field": "messages",
                                "value": {
                                    "metadata": {"phone_number_id": "12"},
                                    "messages": [message],
                                },
                            }
                        ],
                    }
                ],
            }
        ).encode()
        sig = hmac.new(b"test-only-signature", data, hashlib.sha256).hexdigest()
        return self.client.post(
            "/webhook",
            content=data,
            headers={"X-Hub-Signature-256": "sha256=" + sig if signature else "bad"},
        )

    def drain(self):
        with patch.object(
            channel, "deliver", side_effect=lambda db, j: "remote:" + j.key
        ):
            for i in range(15):
                if not channel.tick(self.factory):
                    return
        self.fail("Queue did not drain")

    def test_webhook_to_invoice(self):
        self.channel_setup()
        self.assertEqual(
            self.client.get(
                "/webhook?hub.mode=subscribe&hub.verify_token=test-only&hub.challenge=456"
            ).text,
            "456",
        )
        self.assertEqual(self.inbound("bad", signature=False).status_code, 403)
        self.assertEqual(self.inbound("unknown", sender="15550101011").status_code, 200)
        for _ in range(2):
            self.assertEqual(self.inbound("a1").status_code, 200)
        with (
            patch.object(channel, "download", return_value=(b"fixture", "audio/ogg")),
            patch.object(
                channel, "transcribe", return_value="دو کارٹن ڈالڈا ککنگ آئل ایک لیٹر"
            ),
        ):
            self.drain()
        self.login(self.clerk)
        path = f"/api/v1/conversations/{self.cid}"
        inbox = self.client.get("/api/v1/conversations").json()
        self.assertEqual((len(inbox), inbox[0]["unreadCount"]), (1, 1))
        self.assertEqual(self.client.post(path + "/read").status_code, 200)
        self.assertEqual(
            self.client.get("/api/v1/conversations").json()[0]["unreadCount"], 0
        )
        messages = self.client.get(path + "/messages").json()
        self.assertEqual(len(messages), 2, messages)
        self.assertEqual(messages[0]["type"], "voice")
        self.assertEqual(
            self.client.get("/api/v1" + messages[0]["audioUrl"]).content, b"fixture"
        )
        draft = self.client.get(path + "/draft").json()
        self.assertTrue(draft["canReview"])
        self.assertEqual(draft["total"], 7033.8)
        order = "/api/v1/orders/" + draft["orderId"]
        send = order + "/send-summary"
        p = {"revision": draft["revision"]}
        self.login(self.manager)
        self.assertEqual(self.client.post(send, json=p).status_code, 403)
        self.login(self.clerk)
        summary = self.client.post(send, json=p).json()
        self.assertIn("CONFIRM", summary["text"])
        self.assertEqual(self.client.post(send, json=p).status_code, 409)
        self.drain()
        command = summary["text"].split("Reply ")[1].split(" or ")[0]
        for _ in range(2):
            self.inbound("b2", command)
        self.drain()
        self.assertEqual(self.stock(), 90)
        self.assertEqual(self.client.get(order).json()["status"], "confirmed")
        self.assertTrue(self.client.get(order + "/invoice").content.startswith(b"%PDF"))
        self.assertIsNone(self.client.get(path + "/draft").json())
        with self.factory() as db:
            doc = db.scalar(select(channel.Job).where(channel.Job.kind == "document"))
            self.assertEqual(doc.state, "sent")
            self.assertEqual(db.scalar(select(func.count()).select_from(Order)), 1)

    def test_staff_reply_no_spoof(self):
        self.channel_setup()
        self.login(self.clerk)
        path = f"/api/v1/conversations/{self.cid}/messages"
        data = {"text": "Which carton?", "clientId": str(uuid.uuid4())}
        self.assertEqual(self.client.post(path, json=data).status_code, 409)
        self.inbound("hi", "hello")
        self.drain()
        self.assertEqual(
            self.client.post(path, json={**data, "to": "another"}).status_code, 422
        )
        ids = [self.client.post(path, json=data).json()["id"] for _ in range(2)]
        self.assertEqual(ids[0], ids[1])
        with patch.object(channel, "deliver", side_effect=TimeoutError):
            channel.tick(self.factory)
        self.assertEqual(self.client.get(path).json()[-1]["processingStatus"], "failed")

    def test_failed_summary_invalidates_approval(self):
        from retail import reference

        self.channel_setup()
        self.inbound("x", "2 cartons dalda canola oil")
        self.drain()
        self.login(self.clerk)
        with self.factory() as db:
            o = db.scalar(select(Order))
            old = reference(o)
        path = f"/api/v1/orders/{o.id}/send-summary"
        self.assertEqual(
            self.client.post(path, json={"revision": o.revision}).status_code, 200
        )
        with patch.object(channel, "deliver", side_effect=TimeoutError):
            channel.tick(self.factory)
        self.inbound("y", "confirm " + old)
        self.drain()
        with self.factory() as db:
            updated = db.get(Order, o.id)
            self.assertEqual(updated.status, "draft")
            self.assertNotEqual(updated.revision, o.revision)
        self.assertEqual(self.stock("B"), 54)

    @unittest.skipUnless(
        os.getenv("ORDERSPEAK_TEST_CSV"), "Provide original OrderSpeak CSV"
    )
    def test_twenty_catalogue_cases(self):
        from retail import choices, extract

        self.login(self.manager)
        self.assertEqual(
            self.upload(
                Path(os.environ["ORDERSPEAK_TEST_CSV"]).read_bytes()
            ).status_code,
            200,
        )
        cases = [
            ("2 cartons Dalda Canola Oil 1 L", "100112", 2, "carton"),
            ("two cartons Dalda Cooking Oil 1L", "4000088", 2, "carton"),
            ("Bhai 5 packets Tapal tea 350 g bhej dena", "17905", 5, "unit"),
            ("1 carton Tapal Danedar 170g", "17904", 1, "carton"),
            ("3 units Nestle Milkpak 1 L", "76714", 3, "unit"),
            ("one unit Olpers milk pouch 250 ml", "95200", 1, "unit"),
            ("6 bottles Pepsi 1.5L", "18806", 6, "unit"),
            ("4 units National Salt Pink 800 g", "101938", 4, "unit"),
            ("2 cartons Nestle Milk Milo 180ml", "24722", 2, "carton"),
            ("5 units Taj Black Pepper Powder 50 g", "111015", 5, "unit"),
            ("do carton dalda cooking oil aik litre", "4000088", 2, "carton"),
            ("teen packet tapal chai 350 gram", "17905", 3, "unit"),
            ("ایک کارٹن ڈالڈا کینولا آئل ایک لیٹر", "100112", 1, "carton"),
            ("دو کارٹن ڈالڈا ککنگ آئل ایک لیٹر", "4000088", 2, "carton"),
            ("پانچ پیکٹ ٹیپل چائے ۱۷۰ گرام", "17904", 5, "unit"),
            ("2 cartons Dalda oil", None, 2, "carton"),
            ("2 cartons Olpers Milk 1 L", None, 2, "carton"),
            ("5 packets Tapal tea", None, 5, "unit"),
            ("3 units Unknown brand 650 g", None, 3, "unit"),
            ("two packets National Salt 800 g", None, 2, "unit"),
        ]
        with self.factory() as db:
            products = db.scalars(select(Product)).all()
            for sample, sku, qty, unit in cases:
                with self.subTest(sample=sample):
                    [entry] = extract(sample)
                    self.assertEqual((entry["quantity"], entry["unit"]), (qty, unit))
                    options = choices(products, entry)
                    if sku:
                        self.assertEqual([p.sku for p in options], ["KK-" + sku])
                    else:
                        self.assertNotEqual(len(options), 1)

    def test_last_week_uses_only_same_retailer_and_requires_choice(self):
        from retail import reference
        from datetime import timedelta
        from shop import now

        self.seed()
        for quantity in [1, 2]:
            o, _ = self.retail(f"{quantity} carton Dalda Cooking Oil")
            self.send_for_approval(o.id)
            self.retail("confirm " + reference(o))
            with self.factory.begin() as db:
                db.get(Order, o.id).confirmed_at = now() - timedelta(days=7)
        with self.factory.begin() as db:
            db.add(
                Order(
                    retailer_id=self.other,
                    status="confirmed",
                    confirmed_at=now() - timedelta(days=7),
                    total=10101,
                )
            )
        draft, q = self.retail(
            "Pichlay haftay wala order bhej dein, bas oil double kar dein"
        )
        self.assertEqual(draft.status, "needs_clarification")
        self.assertIn("Which order", q)
        self.assertNotIn("10,101", q)
        self.assertEqual(len(draft.pending_details["previous"]), 2)
        picked, _ = self.retail("1")
        self.assertEqual(
            (picked.id, picked.status, picked.total),
            (draft.id, "draft", Decimal("14067.60")),
        )
        self.assertEqual(self.stock(), 84)

    def test_low_stock_after_summary(self):
        from retail import reference

        self.seed()
        o, _ = self.retail("2 cartons Dalda cooking oil")
        self.send_for_approval(o.id)
        with self.factory.begin() as db:
            db.scalar(select(Product).where(Product.sku == "A")).available_units = 5
        blocked, _ = self.retail("confirm " + reference(o))
        self.assertEqual((blocked.status, self.stock()), ("needs_clarification", 5))
        self.assertEqual(
            self.client.get(f"/api/v1/orders/{o.id}/invoice").status_code, 400
        )
        with self.factory() as db:
            self.assertEqual(
                db.scalar(select(func.count()).select_from(InventoryMovement)), 0
            )

    def test_voice_failure_cannot_create_an_order(self):
        from shop import now

        self.channel_setup()
        self.inbound("v1")
        with (
            patch.object(channel, "download", return_value=(b"test", "audio/ogg")),
            patch.object(channel, "transcribe", side_effect=TimeoutError()),
        ):
            for attempt in range(3):
                with self.factory.begin() as db:
                    db.get(channel.Job, "in:v1").due = now()
                self.assertTrue(channel.tick(self.factory))
        with self.factory() as db:
            self.assertEqual(db.get(channel.Job, "in:v1").state, "failed")
            self.assertEqual(db.scalar(select(func.count()).select_from(Order)), 0)
        self.assertEqual(self.stock(), 102)

    def test_model_result_cannot_set_a_price_or_quantity(self):
        from services.order_extraction_service import ExtractedOrder
        from pydantic import ValidationError

        for extra in [
            {"quantity": True},
            {"quantity": -1},
            {"quantity": 1.5},
            {"quantity": 1001},
            {"quantity": 1, "price": 1},
        ]:
            with self.assertRaises(ValidationError):
                ExtractedOrder.model_validate(
                    {"items": [{"mentioned_name": "tea", "unit": "unit", **extra}]}
                )
