/**
 * Link one social account to the current user (PUT /api/auth/social-media).
 * Owners vet renters through it, so the first rent request requires one;
 * RequestDialog shows this inline when the API says `needs_social_media`.
 */
import { useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/contexts/AuthContext";
import { SOCIAL_PLATFORMS, type SocialPlatform } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

const PLATFORM_LABEL: Record<SocialPlatform, string> = {
  instagram: "Instagram",
  linkedin: "LinkedIn",
  x: "X",
};

export default function SocialMediaForm({
  onLinked,
  onCancel,
  submitLabel = "Guardar y continuar",
}: {
  onLinked: () => void;
  onCancel?: () => void;
  submitLabel?: string;
}) {
  const { linkSocialMedia } = useAuth();
  const [platform, setPlatform] = useState<SocialPlatform>("instagram");
  const [handle, setHandle] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (!handle.trim()) {
      toast.error("Escribe tu usuario de la red social");
      return;
    }
    setBusy(true);
    try {
      await linkSocialMedia(platform, handle.trim());
      toast.success("Red social vinculada.");
      onLinked();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo vincular la red social");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm text-[oklch(0.75_0.008_80)]" style={outfit}>
        Vincula al menos una red social antes de solicitar un palco. Los propietarios la usan para
        conocer a quién le rentan.
      </p>
      <div className="grid grid-cols-[auto_1fr] gap-3 items-end">
        <div className="space-y-1.5">
          <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>Red social</Label>
          <select
            value={platform}
            onChange={(e) => setPlatform(e.target.value as SocialPlatform)}
            className="h-9 rounded-md border border-input bg-transparent px-3 text-sm text-white [&>option]:bg-[oklch(0.13_0.007_260)]"
            style={outfit}
          >
            {SOCIAL_PLATFORMS.map((p) => (
              <option key={p} value={p}>{PLATFORM_LABEL[p]}</option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>Usuario / handle</Label>
          <Input placeholder="@tuusuario" value={handle} onChange={(e) => setHandle(e.target.value)} />
        </div>
      </div>
      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel} style={outfit}>
            Cancelar
          </Button>
        )}
        <Button type="button" onClick={submit} disabled={busy} className="btn-gold rounded-sm">
          {busy ? "Guardando..." : submitLabel}
        </Button>
      </div>
    </div>
  );
}
