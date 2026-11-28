import { Camera, CameraOff, ScanLine } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Button, cx, inputClass } from "./ui";

/**
 * Scan input for QR codes and barcodes.
 *
 * - A handheld USB/Bluetooth scanner types the code and presses Enter, so the text box handles it.
 * - "Camera" uses the device camera (phone or webcam). Browsers allow the camera only on
 *   https:// or http://localhost.
 */
export default function Scanner({ onScan, placeholder = "Scan or type a code, then Enter", autoFocus = true, busy }) {
  const [value, setValue] = useState("");
  const [cameraOn, setCameraOn] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    if (autoFocus && !busy) inputRef.current?.focus();
  }, [autoFocus, busy]);

  function submit(code) {
    const text = (code ?? value).trim();
    if (!text) return;
    setValue("");
    onScan(text);
  }

  return (
    <div className="space-y-3">
      <form onSubmit={(e) => { e.preventDefault(); submit(); }} className="flex gap-2">
        <div className="relative flex-1">
          <ScanLine className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-accent" />
          <input ref={inputRef} value={value} onChange={(e) => setValue(e.target.value)} disabled={busy}
                 placeholder={placeholder} className={cx(inputClass, "pl-10 font-mono")} />
        </div>
        <Button type="button" variant={cameraOn ? "primary" : "ghost"} onClick={() => setCameraOn(!cameraOn)}
                title={cameraOn ? "Stop camera" : "Scan with camera"}>
          {cameraOn ? <CameraOff className="size-4" /> : <Camera className="size-4" />}
          <span className="hidden sm:inline">{cameraOn ? "Stop" : "Camera"}</span>
        </Button>
      </form>
      {cameraOn && <CameraView onCode={(code) => { submit(code); }} onClose={() => setCameraOn(false)} />}
    </div>
  );
}

function CameraView({ onCode, onClose }) {
  const id = useId().replace(/:/g, "");
  const [error, setError] = useState(null);
  const lastRef = useRef({ code: "", at: 0 });
  const onCodeRef = useRef(onCode);
  onCodeRef.current = onCode;

  useEffect(() => {
    let scanner;
    let stopped = false;
    import("html5-qrcode").then(({ Html5Qrcode }) => {
      if (stopped) return;
      scanner = new Html5Qrcode(`cam-${id}`);
      scanner.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        (text) => {
          // Ignore the same code read again within 2 seconds
          const now = Date.now();
          if (text === lastRef.current.code && now - lastRef.current.at < 2000) return;
          lastRef.current = { code: text, at: now };
          onCodeRef.current(text);
        },
        () => {},
      ).catch((e) => setError(e?.message || String(e)));
    });
    return () => {
      stopped = true;
      if (scanner?.isScanning) scanner.stop().catch(() => {});
    };
  }, [id]);

  return (
    <div className="overflow-hidden rounded-2xl bg-chrome p-2">
      <div id={`cam-${id}`} className="mx-auto max-w-sm overflow-hidden rounded-xl" />
      {error && (
        <div className="p-3 text-sm text-chrome-ink">
          Camera unavailable: {error}. Camera scanning needs https:// (or localhost) and permission.
          <button type="button" className="ml-2 underline" onClick={onClose}>Close</button>
        </div>
      )}
    </div>
  );
}
