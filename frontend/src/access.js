// Which roles may open each page. The sidebar and the route guards both read this, so a page is
// never shown to a role that cannot open it. The Admin can open everything (see auth.jsx `can`).
// The backend enforces the same rules on every API call; this only keeps the screens consistent.

export const ROLE_LABEL = {
  ADMIN: "Admin",
  MANAGER: "Logistics Manager",
  STOREKEEPER: "Warehouse Staff",
  PROCUREMENT: "Procurement Officer",
  DISPATCHER: "Dispatch Staff",
  SUPPLIER: "Supplier",
};

export const PAGE_ROLES = {
  dashboard: ["MANAGER"],
  productDetail: ["MANAGER"],
  models: ["MANAGER"],
  alerts: ["MANAGER"],
  replenishment: ["MANAGER", "PROCUREMENT"],
  inventory: ["MANAGER", "STOREKEEPER"],
  adjustments: ["MANAGER", "STOREKEEPER"],
  locations: ["STOREKEEPER"],
  trace: ["MANAGER", "STOREKEEPER", "DISPATCHER"],
  purchaseOrders: ["MANAGER", "STOREKEEPER", "PROCUREMENT"],
  suppliers: ["PROCUREMENT"],
  salesOrders: ["MANAGER", "DISPATCHER"],
  picking: ["MANAGER", "STOREKEEPER"],
  shipments: ["MANAGER", "DISPATCHER"],
  products: ["ADMIN"],
  users: ["ADMIN"],
  settings: ["ADMIN"],
  audit: ["ADMIN"],
  // Supplier portal (external supplier accounts; the Admin can open it too)
  portalOrders: ["SUPPLIER"],
  portalPerformance: ["SUPPLIER"],
};

/** First page for each role after signing in. */
export function homePath(can) {
  if (can("MANAGER")) return "/";
  if (can("PROCUREMENT")) return "/replenishment";
  if (can("STOREKEEPER")) return "/picking";
  if (can("DISPATCHER")) return "/shipments";
  if (can("SUPPLIER")) return "/portal/orders";
  return "/";
}
