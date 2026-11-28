import { Plus, Trash2 } from "lucide-react";
import { Button, cx, fmt, inputClass } from "./ui";

/**
 * Editable order lines: [{product, quantity}].
 * `options` = [{id, label, hint}] products that may be chosen; `qtyKey` = name of the quantity field.
 */
export default function LinesEditor({ lines, onChange, options, qtyKey = "quantity", qtyLabel = "Quantity", extra }) {
  const used = new Set(lines.map((l) => String(l.product)));
  const update = (i, patch) => onChange(lines.map((l, j) => (j === i ? { ...l, ...patch } : l)));

  return (
    <div className="space-y-2">
      <div className="grid grid-cols-[1fr_110px_36px] gap-2 px-1 text-xs font-semibold text-muted">
        <span>Product</span><span>{qtyLabel}</span><span />
      </div>
      {lines.map((line, i) => {
        const opt = options.find((o) => String(o.id) === String(line.product));
        return (
          <div key={i} className="grid grid-cols-[1fr_110px_36px] items-start gap-2">
            <div>
              <select className={inputClass} value={line.product} required
                      onChange={(e) => update(i, { product: e.target.value })}>
                <option value="">Select a product…</option>
                {options.map((o) => (
                  <option key={o.id} value={o.id} disabled={used.has(String(o.id)) && String(o.id) !== String(line.product)}>
                    {o.label}
                  </option>
                ))}
              </select>
              {opt?.hint && <div className="mt-1 px-1 text-xs text-muted">{opt.hint}</div>}
              {extra && opt && extra(opt, line)}
            </div>
            <input className={cx(inputClass, "font-mono")} type="number" min={opt?.min || 1} required
                   value={line[qtyKey]} onChange={(e) => update(i, { [qtyKey]: e.target.value })} />
            <button type="button" onClick={() => onChange(lines.filter((_, j) => j !== i))} title="Remove line"
                    className="grid size-10 place-items-center rounded-xl text-muted transition-colors hover:bg-high-soft hover:text-high">
              <Trash2 className="size-4" />
            </button>
          </div>
        );
      })}
      <Button type="button" variant="ghost" onClick={() => onChange([...lines, { product: "", [qtyKey]: "" }])}>
        <Plus className="size-4" />Add line
      </Button>
    </div>
  );
}

export function money(n) {
  return fmt(Number(n), 2);
}
