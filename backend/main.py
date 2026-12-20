from __future__ import annotations
import os, tempfile, threading
from pathlib import Path
from typing import Optional
from routers.dashboard import router as dashboard_router
from routers.customers import router as customers_router
from routers.products import router as products_router
from routers.orders import router as orders_router
from routers.me import router as me_router
from routers.voice_orders import router as voice_orders_router
from routers.conversations import router as conversations_router
from routers.dashboard import router as dashboard_router
from fastapi import FastAPI, File, HTTPException, UploadFile
APP_DIR=Path(__file__).resolve().parent
MODEL_NAME=os.getenv("WHISPER_MODEL","small")
DEVICE=os.getenv("WHISPER_DEVICE","cpu")
COMPUTE_TYPE=os.getenv("WHISPER_COMPUTE_TYPE","int8")
MAX_AUDIO_BYTES=10*1024*1024
ALLOWED={".wav",".mp3",".m4a",".mp4",".webm",".ogg",".flac",".aac"}
app=FastAPI(title="OrderSpeak Urdu Speech Service",version="1.0.0")
app.include_router(products_router)
app.include_router(customers_router)
app.include_router(orders_router)
app.include_router(dashboard_router)
app.include_router(voice_orders_router)
app.include_router(dashboard_router)
app.include_router(conversations_router)
app.include_router(me_router)
_model: Optional[object]=None
_model_lock=threading.Lock()
_transcribe_lock=threading.Lock()
def get_model():
 global _model
 if _model is None:
  with _model_lock:
   if _model is None:
    # Import lazily so /health remains available before model initialization.
    from faster_whisper import WhisperModel
    _model=WhisperModel(MODEL_NAME,device=DEVICE,compute_type=COMPUTE_TYPE,download_root=str(APP_DIR/"models"))
 return _model
@app.get("/health")
def health():
 return {"status":"healthy","service":"orderspeak-speech","model":MODEL_NAME,"model_loaded":_model is not None,"device":DEVICE}
@app.post("/transcribe")
async def transcribe(file: UploadFile=File(...)):
 suffix=Path(file.filename or "voice.wav").suffix.lower()
 if suffix not in ALLOWED: raise HTTPException(415,"Unsupported audio format.")
 data=await file.read(MAX_AUDIO_BYTES+1)
 if not data: raise HTTPException(400,"Audio file is empty.")
 if len(data)>MAX_AUDIO_BYTES: raise HTTPException(413,"Audio must be 10 MB or smaller.")
 temp_path=None
 try:
  with tempfile.NamedTemporaryFile(delete=False,suffix=suffix) as tmp:
   tmp.write(data); temp_path=tmp.name
  with _transcribe_lock:
   model=get_model()
   segments,info=model.transcribe(temp_path,language="ur",beam_size=5,vad_filter=True,condition_on_previous_text=False)
   text=" ".join(segment.text.strip() for segment in segments).strip()
  if not text: raise HTTPException(422,"No speech was detected.")
  return {"status":"success","text":text,"language":info.language,"duration":round(float(info.duration or 0),2),"model":MODEL_NAME}
 except HTTPException: raise
 except Exception as exc: raise HTTPException(502,f"Speech recognition failed: {type(exc).__name__}: {exc}")
 finally:
  if temp_path:
   try: os.unlink(temp_path)
   except OSError: pass
