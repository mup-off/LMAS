// Live updates over a WebSocket (Django Channels). Every stock movement is pushed to open screens.
import { useEffect, useRef } from "react";
import { getAccessToken } from "./api";

const listeners = new Set();
let socket = null;
let retryTimer = null;
let wanted = false;
let attempts = 0;

export function connectLive() {
  wanted = true;
  if (socket && socket.readyState <= 1) return;
  const token = getAccessToken();
  if (!token) return;
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${proto}://${window.location.host}/ws/events/?token=${encodeURIComponent(token)}`);
  socket.onopen = () => { attempts = 0; };
  socket.onmessage = (msg) => {
    let event;
    try { event = JSON.parse(msg.data); } catch { return; }
    listeners.forEach((fn) => fn(event));
  };
  socket.onclose = () => {
    socket = null;
    if (!wanted) return;
    // Reconnect with back-off (1 s, 2 s, 4 s … up to 30 s); a fresh token is read on each try.
    attempts += 1;
    retryTimer = setTimeout(connectLive, Math.min(30000, 1000 * 2 ** (attempts - 1)));
  };
}

export function disconnectLive() {
  wanted = false;
  clearTimeout(retryTimer);
  socket?.close();
  socket = null;
}

export function onLiveEvent(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Call `reload` (debounced) whenever a live event arrives. */
export function useLiveReload(reload, delay = 400) {
  const ref = useRef(reload);
  ref.current = reload;
  useEffect(() => {
    let timer;
    const off = onLiveEvent(() => {
      clearTimeout(timer);
      timer = setTimeout(() => ref.current?.(), delay);
    });
    return () => { off(); clearTimeout(timer); };
  }, [delay]);
}
