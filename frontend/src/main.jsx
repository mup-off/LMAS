import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { PAGE_ROLES, homePath } from "./access";
import { AuthProvider, useAuth } from "./auth";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import Adjustments from "./pages/Adjustments";
import Alerts from "./pages/Alerts";
import AuditLog from "./pages/AuditLog";
import Dashboard from "./pages/Dashboard";
import Inventory from "./pages/Inventory";
import Labels from "./pages/Labels";
import Locations from "./pages/Locations";
import Login from "./pages/Login";
import Models from "./pages/Models";
import Picking, { PickListScreen } from "./pages/Picking";
import PortalOrders, { PortalOrderDetail, PortalPerformance } from "./pages/Portal";
import ProductDetail from "./pages/ProductDetail";
import Products, { ProductFormPage } from "./pages/Products";
import PurchaseOrders, { PurchaseOrderDetail } from "./pages/PurchaseOrders";
import Replenishment from "./pages/Replenishment";
import SalesOrders, { SalesOrderDetail } from "./pages/SalesOrders";
import Settings from "./pages/Settings";
import Shipments from "./pages/Shipments";
import Suppliers, { SupplierFormPage } from "./pages/Suppliers";
import Trace from "./pages/Trace";
import Users, { UserFormPage } from "./pages/Users";
import "./index.css";

function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="p-8"><Loading label="Checking session" /></div>;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  return children;
}

/** Pages a role may not open redirect to that role's home page (the API refuses the data anyway). */
function Allow({ page, children }) {
  const { can } = useAuth();
  return can(...PAGE_ROLES[page]) ? children : <Navigate to={homePath(can)} replace />;
}

/** "/" is the Logistics Manager's dashboard; other roles go to where their work is. */
function Home() {
  const { can } = useAuth();
  return can("MANAGER") ? <Dashboard /> : <Navigate to={homePath(can)} replace />;
}

const page = (name, element) => <Allow page={name}>{element}</Allow>;

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/labels" element={<RequireAuth>{page("trace", <Labels />)}</RequireAuth>} />
          <Route element={<RequireAuth><Layout /></RequireAuth>}>
            <Route index element={<Home />} />
            <Route path="products/:id" element={page("productDetail", <ProductDetail />)} />
            <Route path="replenishment" element={page("replenishment", <Replenishment />)} />
            <Route path="inventory" element={page("inventory", <Inventory />)} />
            <Route path="adjustments" element={page("adjustments", <Adjustments />)} />
            <Route path="locations" element={page("locations", <Locations />)} />
            <Route path="purchase-orders" element={page("purchaseOrders", <PurchaseOrders />)} />
            <Route path="purchase-orders/:id" element={page("purchaseOrders", <PurchaseOrderDetail />)} />
            <Route path="suppliers" element={page("suppliers", <Suppliers />)} />
            <Route path="suppliers/new" element={page("suppliers", <SupplierFormPage />)} />
            <Route path="suppliers/:id" element={page("suppliers", <SupplierFormPage />)} />
            <Route path="sales-orders" element={page("salesOrders", <SalesOrders />)} />
            <Route path="sales-orders/:id" element={page("salesOrders", <SalesOrderDetail />)} />
            <Route path="picking" element={page("picking", <Picking />)} />
            <Route path="picking/:id" element={page("picking", <PickListScreen />)} />
            <Route path="shipments" element={page("shipments", <Shipments />)} />
            <Route path="trace" element={page("trace", <Trace />)} />
            <Route path="trace/:lotNumber" element={page("trace", <Trace />)} />
            <Route path="alerts" element={page("alerts", <Alerts />)} />
            <Route path="models" element={page("models", <Models />)} />
            <Route path="admin/products" element={page("products", <Products />)} />
            <Route path="admin/products/new" element={page("products", <ProductFormPage />)} />
            <Route path="admin/products/:id" element={page("products", <ProductFormPage />)} />
            <Route path="portal/orders" element={page("portalOrders", <PortalOrders />)} />
            <Route path="portal/orders/:id" element={page("portalOrders", <PortalOrderDetail />)} />
            <Route path="portal/performance" element={page("portalPerformance", <PortalPerformance />)} />
            <Route path="admin/users" element={page("users", <Users />)} />
            <Route path="admin/users/new" element={page("users", <UserFormPage />)} />
            <Route path="admin/users/:id" element={page("users", <UserFormPage />)} />
            <Route path="admin/settings" element={page("settings", <Settings />)} />
            <Route path="admin/audit" element={page("audit", <AuditLog />)} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
);
