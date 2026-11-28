import { Printer } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Button, ErrorNote, Loading } from "../components/ui";
import { useApi } from "../useApi";

/** Printable QR labels for lots: /labels?lots=12,13,14  (opens in its own tab, without the sidebar). */
export default function Labels() {
  const [params] = useSearchParams();
  const ids = (params.get("lots") || "").split(",").filter(Boolean);
  const copies = Math.max(1, Math.min(50, Number(params.get("copies")) || 1));
  const { data, error, loading } = useApi(
    () => Promise.all(ids.map((id) => api(`inventory/lots/${id}/`))), [params.get("lots")]);

  if (loading) return <div className="p-8"><Loading /></div>;
  const labels = (data || []).flatMap((lot) => Array.from({ length: copies }, (_, i) => ({ ...lot, copy: i })));

  return (
    <div className="min-h-screen bg-white p-6 text-black print:p-0">
      <style>{`@media print { @page { margin: 8mm; } body { background: white !important; } }`}</style>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3 print:hidden">
        <div>
          <h1 className="font-display text-2xl font-bold">Lot labels</h1>
          <p className="text-sm text-gray-600">{labels.length} label{labels.length === 1 ? "" : "s"}. Stick one on each pallet or carton; scanning it opens the lot trace and confirms picks.</p>
        </div>
        <Button onClick={() => window.print()}><Printer className="size-4" />Print</Button>
      </div>
      <ErrorNote error={error} />
      <div className="grid grid-cols-[repeat(auto-fill,minmax(85mm,1fr))] gap-3 print:gap-2">
        {labels.map((lot) => (
          <div key={`${lot.id}-${lot.copy}`}
               className="flex break-inside-avoid items-center gap-4 rounded-lg border-2 border-black p-3"
               style={{ height: "42mm" }}>
            <QRCodeSVG value={lot.qr_payload} size={128} level="M" marginSize={0} />
            <div className="min-w-0 flex-1">
              <div className="text-[10px] font-semibold tracking-widest text-gray-500 uppercase">LMAS · Lot</div>
              <div className="font-mono text-xl leading-tight font-bold">{lot.lot_number}</div>
              <div className="mt-1 font-mono text-sm font-semibold">{lot.product_sku}</div>
              {lot.expiry_date && <div className="mt-1 text-sm">Expiry <span className="font-mono font-bold">{lot.expiry_date}</span></div>}
              <div className="mt-1 text-[10px] text-gray-500">Received {new Date(lot.created_at).toLocaleDateString()}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
