import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Route, Switch } from "wouter";
import ErrorBoundary from "./components/ErrorBoundary";
import { ScrollToHash } from "./components/HashLink";
import RequireAuth from "./components/auth/RequireAuth";
import { AuthProvider } from "./contexts/AuthContext";
import Home from "./pages/Home";
import Explore from "./pages/Explore";
import Auth from "./pages/Auth";
import Confirm from "./pages/Confirm";
import ResetPassword from "./pages/ResetPassword";
import Preferences from "./pages/Preferences";
import RenterDashboard from "./pages/RenterDashboard";
import OwnerDashboard from "./pages/OwnerDashboard";
import Solicitudes from "./pages/Solicitudes";
import NotFound from "./pages/NotFound";
import OwnerOnboarding from "./pages/OwnerOnboarding";
import BecomeOwner from "./pages/BecomeOwner";
import PrivateListing from "./pages/PrivateListing";

function Router() {
  return (
    <Switch>
      <Route path="/" component={Home} />
      <Route path="/explorar" component={Explore} />
      <Route path="/palco/:id" component={PrivateListing} />
      <Route path="/acceso" component={Auth} />
      <Route path="/restablecer" component={ResetPassword} />
      <Route path="/confirmar">
        <RequireAuth>
          <Confirm />
        </RequireAuth>
      </Route>
      <Route path="/preferencias">
        <RequireAuth>
          <Preferences />
        </RequireAuth>
      </Route>
      <Route path="/mis-reservas">
        {/* Every account can rent (owners included, just not their own
            suites), so everyone has a rental history here. */}
        <RequireAuth>
          <RenterDashboard />
        </RequireAuth>
      </Route>
      <Route path="/publicar">
        {/* "Publica tu palco": starts owner onboarding for the logged-in
            account, then continues to /bienvenida. Guests are sent to
            /acceso with next=/publicar so the intent survives signup and
            email confirmation. */}
        <RequireAuth>
          <BecomeOwner />
        </RequireAuth>
      </Route>
      <Route path="/bienvenida">
        <RequireAuth owner>
          <OwnerOnboarding />
        </RequireAuth>
      </Route>
      <Route path="/mis-palcos">
        <RequireAuth owner>
          <OwnerDashboard />
        </RequireAuth>
      </Route>
      <Route path="/solicitudes">
        <RequireAuth owner>
          <Solicitudes />
        </RequireAuth>
      </Route>
      <Route component={NotFound} />
    </Switch>
  );
}

function App() {
  return (
    <ErrorBoundary>
      <AuthProvider>
        <TooltipProvider>
          <Toaster />
          <ScrollToHash />
          <Router />
        </TooltipProvider>
      </AuthProvider>
    </ErrorBoundary>
  );
}

export default App;
