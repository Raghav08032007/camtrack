import React, { useEffect, useState } from "react";
import { getToken } from "../api.js";

export default function ProtectedMedia({ url, video = false, ...props }) {
  const [src,setSrc] = useState("");
  const [failed,setFailed] = useState(false);
  useEffect(()=>{
    const controller=new AbortController(); let objectUrl="";
    setSrc("");setFailed(false);
    fetch(url,{headers:{Authorization:`Bearer ${getToken()}`},signal:controller.signal})
      .then(r=>{if(!r.ok)throw new Error("Media unavailable");return r.blob();})
      .then(blob=>{if(!controller.signal.aborted){objectUrl=URL.createObjectURL(blob);setSrc(objectUrl);}})
      .catch(()=>{if(!controller.signal.aborted)setFailed(true);});
    return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);};
  },[url]);
  if(!src)return <div className="p-4 text-xs text-slate-400">{failed?"Media unavailable":"Loading media…"}</div>;
  return video?<video src={src} {...props}/>:<img src={src} {...props}/>;
}

