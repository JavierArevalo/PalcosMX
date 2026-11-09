/**
 * /acceso — Screen 1: log in or create an account. One kind of account
 * for everyone: anyone can rent, and owning suites is added later through
 * "Publica tu palco" (/publicar). A social handle is asked for at the
 * first rent request, not here, so signup stays short.
 */
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useLocation, useSearch } from "wouter";
import { toast } from "sonner";
import AppShell from "@/components/layout/AppShell";
import { useAuth } from "@/contexts/AuthContext";
import { forgotPassword } from "@/lib/api";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;
const serif = { fontFamily: "'Cormorant Garamond', serif" } as const;

// ---------------------------------------------------------------------------
// Schemas
// ---------------------------------------------------------------------------

const loginSchema = z.object({
  email: z.string().email("Correo inválido"),
  password: z.string().min(1, "Ingresa tu contraseña"),
});
type LoginValues = z.infer<typeof loginSchema>;

const forgotSchema = z.object({
  email: z.string().email("Correo inválido"),
});
type ForgotValues = z.infer<typeof forgotSchema>;

const signupSchema = z.object({
  name: z.string().min(1, "Ingresa tu nombre completo"),
  email: z.string().email("Correo inválido"),
  password: z.string().min(8, "Usa al menos 8 caracteres").max(128, "Usa máximo 128 caracteres"),
  location: z.string().optional(),
});
type SignupValues = z.infer<typeof signupSchema>;

/** Where to land after logging in when no `next` was requested. */
function homeFor(me: { owner: unknown }): string {
  return me.owner ? "/mis-palcos" : "/explorar";
}

// ---------------------------------------------------------------------------
// Shared field wrapper
// ---------------------------------------------------------------------------

function Field({ label, error, children }: { label: string; error?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label className="text-xs tracking-wide text-[oklch(0.65_0.010_260)]" style={outfit}>
        {label}
      </Label>
      {children}
      {error && (
        <p className="text-xs text-red-400" style={outfit}>
          {error}
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Login
// ---------------------------------------------------------------------------

function LoginForm({ next }: { next?: string | null }) {
  const { login } = useAuth();
  const [, navigate] = useLocation();
  const [forgot, setForgot] = useState(false);
  const form = useForm<LoginValues>({ resolver: zodResolver(loginSchema) });

  if (forgot) {
    return <ForgotPasswordForm initialEmail={form.getValues("email")} onBack={() => setForgot(false)} />;
  }

  const onSubmit = async (values: LoginValues) => {
    try {
      const me = await login(values.email, values.password);
      toast.success(`¡Bienvenido de vuelta, ${me.name.split(" ")[0]}!`);
      navigate(next || homeFor(me));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo iniciar sesión");
    }
  };

  return (
    <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-5">
      <Field label="Correo electrónico" error={form.formState.errors.email?.message}>
        <Input type="email" placeholder="tu@correo.com" autoComplete="email" {...form.register("email")} />
      </Field>
      <Field label="Contraseña" error={form.formState.errors.password?.message}>
        <Input type="password" placeholder="••••••••" autoComplete="current-password" {...form.register("password")} />
      </Field>
      <Button type="submit" disabled={form.formState.isSubmitting} className="btn-gold w-full py-5 rounded-sm text-sm">
        {form.formState.isSubmitting ? "Iniciando..." : "Iniciar Sesión"}
      </Button>
      <div className="text-center">
        <button
          type="button"
          onClick={() => setForgot(true)}
          className="text-xs text-[oklch(0.58_0.010_260)] hover:text-[oklch(0.82_0.10_80)] transition-colors"
          style={outfit}
        >
          ¿Olvidaste tu contraseña?
        </button>
      </div>
    </form>
  );
}

// ---------------------------------------------------------------------------
// Forgot password — asks for the email and sends a single-use link. The
// server answers the same whether or not the account exists.
// ---------------------------------------------------------------------------

function ForgotPasswordForm({ initialEmail, onBack }: { initialEmail?: string; onBack: () => void }) {
  const [sent, setSent] = useState(false);
  const form = useForm<ForgotValues>({
    resolver: zodResolver(forgotSchema),
    defaultValues: { email: initialEmail ?? "" },
  });

  const onSubmit = async (values: ForgotValues) => {
    try {
      await forgotPassword(values.email);
      setSent(true);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo enviar el enlace");
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-2xl font-bold text-white" style={serif}>
          Restablecer contraseña
        </h2>
        <p className="text-sm text-[oklch(0.58_0.010_260)] mt-1" style={outfit}>
          Escribe el correo de tu cuenta y te enviaremos un enlace para elegir una nueva contraseña.
        </p>
      </div>

      {sent ? (
        <p
          className="text-sm text-[oklch(0.82_0.10_80)] border border-[oklch(0.72_0.12_75/40%)] bg-[oklch(0.72_0.12_75/10%)] rounded-sm px-4 py-3"
          style={outfit}
        >
          Si el correo existe, te enviamos un enlace para restablecer tu contraseña.
        </p>
      ) : (
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-5">
          <Field label="Correo electrónico" error={form.formState.errors.email?.message}>
            <Input type="email" placeholder="tu@correo.com" autoComplete="email" {...form.register("email")} />
          </Field>
          <Button type="submit" disabled={form.formState.isSubmitting} className="btn-gold w-full py-5 rounded-sm text-sm">
            {form.formState.isSubmitting ? "Enviando..." : "Enviar enlace"}
          </Button>
        </form>
      )}

      <div className="text-center">
        <button
          type="button"
          onClick={onBack}
          className="text-xs text-[oklch(0.58_0.010_260)] hover:text-[oklch(0.82_0.10_80)] transition-colors"
          style={outfit}
        >
          Volver a iniciar sesión
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Signup
// ---------------------------------------------------------------------------

function SignupForm({ next }: { next?: string | null }) {
  const { signup } = useAuth();
  const [, navigate] = useLocation();
  const form = useForm<SignupValues>({ resolver: zodResolver(signupSchema) });

  const onSubmit = async (values: SignupValues) => {
    try {
      await signup({
        name: values.name,
        email: values.email,
        password: values.password,
        location: values.location || "",
      });
      toast.success("Cuenta creada. Revisa tu código de confirmación.");
      // Keep the original intent (e.g. /publicar) through confirmation.
      navigate(next ? `/confirmar?next=${encodeURIComponent(next)}` : "/confirmar");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo crear la cuenta");
    }
  };

  return (
    <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-5">
      <Field label="Nombre completo" error={form.formState.errors.name?.message}>
        <Input placeholder="Tu nombre" autoComplete="name" {...form.register("name")} />
      </Field>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Field label="Correo electrónico" error={form.formState.errors.email?.message}>
          <Input type="email" placeholder="tu@correo.com" autoComplete="email" {...form.register("email")} />
        </Field>
        <Field label="Contraseña" error={form.formState.errors.password?.message}>
          <Input type="password" placeholder="••••••••" autoComplete="new-password" {...form.register("password")} />
        </Field>
      </div>
      <Field label="Ciudad (opcional)">
        <Input placeholder="p. ej. Monterrey" {...form.register("location")} />
      </Field>
      <p className="text-xs text-[oklch(0.50_0.008_260)] -mt-2" style={outfit}>
        Con una sola cuenta puedes rentar palcos y, cuando quieras, publicar los tuyos.
      </p>

      <Button type="submit" disabled={form.formState.isSubmitting} className="btn-gold w-full py-5 rounded-sm text-sm">
        {form.formState.isSubmitting ? "Creando cuenta..." : "Crear Cuenta"}
      </Button>
    </form>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default function Auth() {
  const search = useSearch();
  const searchParams = new URLSearchParams(search);
  const next = searchParams.get("next");
  // Arriving with an intent (e.g. "Publica tu palco" → next=/publicar)
  // usually means a new user, so open the signup tab.
  const preferSignup = next === "/publicar";

  return (
    <AppShell>
      <div className="max-w-lg mx-auto">
        <div className="text-center mb-10">
          <div className="flex items-center justify-center gap-4 mb-3">
            <div className="gold-divider" />
            <span className="text-xs tracking-widest uppercase text-[oklch(0.72_0.12_75)] font-medium" style={outfit}>
              Acceso
            </span>
            <div className="gold-divider rotate-180" />
          </div>
          <h1 className="text-4xl sm:text-5xl font-bold text-white" style={serif}>
            Bienvenido a <span className="text-gold-gradient italic">Palcos</span>
          </h1>
        </div>

        <div className="bg-[oklch(0.13_0.007_260)] border border-white/6 rounded-lg p-6 sm:p-8">
          <Tabs defaultValue={preferSignup ? "signup" : "login"}>
            <TabsList className="w-full mb-6">
              <TabsTrigger value="login" className="flex-1" style={outfit}>
                Iniciar Sesión
              </TabsTrigger>
              <TabsTrigger value="signup" className="flex-1" style={outfit}>
                Crear Cuenta
              </TabsTrigger>
            </TabsList>
            <TabsContent value="login">
              <LoginForm next={next} />
            </TabsContent>
            <TabsContent value="signup">
              <SignupForm next={next} />
            </TabsContent>
          </Tabs>
        </div>
      </div>
    </AppShell>
  );
}
