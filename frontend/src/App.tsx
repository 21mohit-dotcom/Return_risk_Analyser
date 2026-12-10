import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";
import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { CustomersPage } from "./pages/CustomersPage";
import { LoginPage } from "./pages/LoginPage";
import { QueuePage } from "./pages/QueuePage";
import { RulesPage } from "./pages/RulesPage";
import { ScorePage } from "./pages/ScorePage";

// The two pages with charts load Recharts (a big library) only when first opened,
// so the login page and the review queue download less.
const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage })));
const AdminConsole = lazy(() => import("./pages/AdminConsole").then((m) => ({ default: m.AdminConsole })));
const ModelPage = lazy(() => import("./pages/ModelPage").then((m) => ({ default: m.ModelPage })));
const RetrainingPage = lazy(() => import("./pages/RetrainingPage").then((m) => ({ default: m.RetrainingPage })));
const MonitoringPage = lazy(() => import("./pages/MonitoringPage").then((m) => ({ default: m.MonitoringPage })));
const CustomerPage = lazy(() => import("./pages/CustomerPage").then((m) => ({ default: m.CustomerPage })));

export function App() {
  const { user, restoring } = useAuth();
  if (restoring) return null; // a split second while a saved login is checked
  if (!user) return <LoginPage />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={user.role === "admin" ? <Suspense><AdminConsole /></Suspense> : <Navigate to="/queue" replace />} />
        <Route path="queue" element={<QueuePage />} />
        <Route path="customers" element={<CustomersPage />} />
        <Route path="customers/:id" element={<Suspense><CustomerPage /></Suspense>} />
        <Route path="analytics" element={<Suspense><AnalyticsPage /></Suspense>} />
        <Route path="model" element={<Suspense><ModelPage /></Suspense>} />
        <Route path="retraining" element={<Suspense><RetrainingPage /></Suspense>} />
        <Route path="health" element={<Suspense><MonitoringPage /></Suspense>} />
        <Route path="rules" element={<RulesPage />} />
        <Route path="score" element={<ScorePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
