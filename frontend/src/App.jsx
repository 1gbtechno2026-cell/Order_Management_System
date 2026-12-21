import { Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./layouts/AppLayout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { LoginPage } from "./pages/LoginPage";
import { DashboardPage } from "./pages/DashboardPage";
import { OrdersPage } from "./pages/OrdersPage";
import { OrderFormPage } from "./pages/OrderFormPage";
import { OrderDetailPage } from "./pages/OrderDetailPage";
import { ImportPage } from "./pages/ImportPage";
import { FundsPage } from "./pages/FundsPage";
import { ReportsPage } from "./pages/ReportsPage";
import { UsersPage } from "./pages/UsersPage";
import { PlatformsPage } from "./pages/master/PlatformsPage";
import { PlatformAccountsPage } from "./pages/master/PlatformAccountsPage";
import { BrandsPage } from "./pages/master/BrandsPage";
import { ModelsPage } from "./pages/master/ModelsPage";
import { VariantsPage } from "./pages/master/VariantsPage";
import { CustomerTypesPage } from "./pages/master/CustomerTypesPage";
import { BillingPartiesPage } from "./pages/master/BillingPartiesPage";
import { PaymentMethodsPage } from "./pages/master/PaymentMethodsPage";
import { PaymentCardsPage } from "./pages/master/PaymentCardsPage";
import { OrderStatusesPage } from "./pages/master/OrderStatusesPage";
import { CompaniesPage } from "./pages/master/CompaniesPage";
import { BanksPage } from "./pages/master/BanksPage";
import { CAN_IMPORT, CAN_MANAGE_USERS, CAN_WRITE_ORDERS } from "./utils/roles";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route
        element={
          <ProtectedRoute>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />

        <Route path="/orders" element={<OrdersPage />} />
        <Route
          path="/orders/new"
          element={
            <ProtectedRoute roles={CAN_WRITE_ORDERS}>
              <OrderFormPage />
            </ProtectedRoute>
          }
        />
        <Route path="/orders/:id" element={<OrderDetailPage />} />
        <Route
          path="/orders/:id/edit"
          element={
            <ProtectedRoute roles={CAN_WRITE_ORDERS}>
              <OrderFormPage />
            </ProtectedRoute>
          }
        />

        <Route
          path="/import"
          element={
            <ProtectedRoute roles={CAN_IMPORT}>
              <ImportPage />
            </ProtectedRoute>
          }
        />

        <Route path="/funds" element={<FundsPage />} />
        <Route path="/reports" element={<ReportsPage />} />

        <Route path="/master/platforms" element={<PlatformsPage />} />
        <Route path="/master/platform-accounts" element={<PlatformAccountsPage />} />
        <Route path="/master/brands" element={<BrandsPage />} />
        <Route path="/master/models" element={<ModelsPage />} />
        <Route path="/master/variants" element={<VariantsPage />} />
        <Route path="/master/customer-types" element={<CustomerTypesPage />} />
        <Route path="/master/billing-parties" element={<BillingPartiesPage />} />
        <Route path="/master/payment-methods" element={<PaymentMethodsPage />} />
        <Route path="/master/payment-cards" element={<PaymentCardsPage />} />
        <Route path="/master/order-statuses" element={<OrderStatusesPage />} />
        <Route path="/master/companies" element={<CompaniesPage />} />
        <Route path="/master/banks" element={<BanksPage />} />

        <Route
          path="/users"
          element={
            <ProtectedRoute roles={CAN_MANAGE_USERS}>
              <UsersPage />
            </ProtectedRoute>
          }
        />
      </Route>

      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}
