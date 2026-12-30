"""Atomic JSON-backed storage."""
import json,os
def load_json(path,default=None):
 try:
  with open(path,encoding="utf-8") as f:return json.load(f)
 except (OSError,ValueError):return {} if default is None else default
def save_json(path,value):
 os.makedirs(os.path.dirname(path) or ".",exist_ok=True); tmp=path+".tmp"
 with open(tmp,"w",encoding="utf-8") as f:json.dump(value,f,ensure_ascii=False,indent=2)
 os.replace(tmp,path)
