import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import Adjustments from "./pages/Adjustments";
import Alerts from "./pages/Alerts";
import AuditLog from "./pages/AuditLog";
import Dashboard from "./pages/Dashboard";
import Inventory from "./pages/Inventory";
import Labels from "./pages/Labels";
import Login from "./pages/Login";
import Models from "./pages/Models";
import Picking, { PickListScreen } from "./pages/Picking";
import ProductDetail from "./pages/ProductDetail";
import Products from "./pages/Products";
import PurchaseOrders, { PurchaseOrderDetail } from "./pages/PurchaseOrders";
import SalesOrders, { SalesOrderDetail } from "./pages/SalesOrders";
import Settings from "./pages/Settings";
import Shipments from "./pages/Shipments";
import Trace from "./pages/Trace";
import Users from "./pages/Users";
import "./index.css";

function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="p-8"><Loading label="Checking session" /></div>;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  return children;
}

/** Only these roles (and the Admin) may open the page; others go to their home page. */
function RequireRole({ roles, children }) {
  const { can } = useAuth();
  return can(...roles) ? children : <Navigate to="/" replace />;
}

/** Each role starts where its work is: Managers on the dashboard, Storekeepers on picking, Dispatchers on shipments. */
function Home() {
  const { can } = useAuth();
  if (can("MANAGER")) return <Dashboard />;
  if (can("DISPATCHER")) return <Navigate to="/shipments" replace />;
  return <Navigate to="/picking" replace />;
}

const MANAGER = ["MANAGER"];
const ADMIN = ["ADMIN"];

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/labels" element={<RequireAuth><Labels /></RequireAuth>} />
          <Route element={<RequireAuth><Layout /></RequireAuth>}>
            <Route index element={<Home />} />
            <Route path="products/:id" element={<RequireRole roles={MANAGER}><ProductDetail /></RequireRole>} />
            <Route path="inventory" element={<Inventory />} />
            <Route path="purchase-orders" element={<RequireRole roles={["MANAGER", "STOREKEEPER"]}><PurchaseOrders /></RequireRole>} />
            <Route path="purchase-orders/:id" element={<RequireRole roles={["MANAGER", "STOREKEEPER"]}><PurchaseOrderDetail /></RequireRole>} />
            <Route path="sales-orders" element={<RequireRole roles={MANAGER}><SalesOrders /></RequireRole>} />
            <Route path="sales-orders/:id" element={<RequireRole roles={MANAGER}><SalesOrderDetail /></RequireRole>} />
            <Route path="picking" element={<RequireRole roles={["MANAGER", "STOREKEEPER"]}><Picking /></RequireRole>} />
            <Route path="picking/:id" element={<RequireRole roles={["MANAGER", "STOREKEEPER"]}><PickListScreen /></RequireRole>} />
            <Route path="shipments" element={<RequireRole roles={["MANAGER", "DISPATCHER"]}><Shipments /></RequireRole>} />
            <Route path="adjustments" element={<RequireRole roles={["MANAGER", "STOREKEEPER"]}><Adjustments /></RequireRole>} />
            <Route path="trace" element={<Trace />} />
            <Route path="trace/:lotNumber" element={<Trace />} />
            <Route path="alerts" element={<Alerts />} />
            <Route path="models" element={<RequireRole roles={MANAGER}><Models /></RequireRole>} />
            <Route path="admin/products" element={<RequireRole roles={ADMIN}><Products /></RequireRole>} />
            <Route path="admin/users" element={<RequireRole roles={ADMIN}><Users /></RequireRole>} />
            <Route path="admin/settings" element={<RequireRole roles={ADMIN}><Settings /></RequireRole>} />
            <Route path="admin/audit" element={<RequireRole roles={ADMIN}><AuditLog /></RequireRole>} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
);
