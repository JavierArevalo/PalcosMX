/**
 * /restablecer — set a new password from the single-use link emailed by
 * POST /api/auth/forgot-password. The token travels in the query string;
 * the server only knows its hash and refuses it once used or after an hour.
 */
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, useLocation, useSearch } from "wouter";
import { toast } from "sonner";
import AppShell from "@/components/layout/AppShell";
import { resetPassword } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;
const serif = { fontFamily: "'Cormorant Garamond', serif" } as const;

const schema = z
  .object({
    password: z.string().min(8, "Usa al menos 8 caracteres").max(128, "Usa máximo 128 caracteres"),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Las contraseñas no coinciden" });
type Values = z.infer<typeof schema>;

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

export default function ResetPassword() {
  const token = new URLSearchParams(useSearch()).get("token") ?? "";
  const [, navigate] = useLocation();
  const form = useForm<Values>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: Values) => {
    try {
      await resetPassword(token, values.password);
      toast.success("Contraseña actualizada. Inicia sesión con tu nueva contraseña.");
      navigate("/acceso");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo restablecer la contraseña");
    }
  };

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
            Nueva <span className="text-gold-gradient italic">Contraseña</span>
          </h1>
        </div>

        <div className="bg-[oklch(0.13_0.007_260)] border border-white/6 rounded-lg p-6 sm:p-8">
          {token ? (
            <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-5">
              <Field label="Nueva contraseña" error={form.formState.errors.password?.message}>
                <Input type="password" placeholder="••••••••" autoComplete="new-password" {...form.register("password")} />
              </Field>
              <Field label="Repite la contraseña" error={form.formState.errors.confirm?.message}>
                <Input type="password" placeholder="••••••••" autoComplete="new-password" {...form.register("confirm")} />
              </Field>
              <Button type="submit" disabled={form.formState.isSubmitting} className="btn-gold w-full py-5 rounded-sm text-sm">
                {form.formState.isSubmitting ? "Guardando..." : "Guardar contraseña"}
              </Button>
              <p className="text-xs text-[oklch(0.50_0.008_260)] text-center" style={outfit}>
                El enlace vence en 60 minutos y solo funciona una vez.
              </p>
            </form>
          ) : (
            <div className="text-center space-y-4">
              <p className="text-sm text-[oklch(0.58_0.010_260)]" style={outfit}>
                Este enlace no es válido. Pide uno nuevo desde la pantalla de acceso.
              </p>
              <Link href="/acceso" className="text-sm text-[oklch(0.82_0.10_80)] hover:text-white transition-colors" style={outfit}>
                Ir a iniciar sesión
              </Link>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
