"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Loader2, Users } from "lucide-react";
import { toast } from "sonner";
import { apiFetch } from "@/lib/api-client";
import {
  isDemoMode,
  type DemoBuyerPersona,
  type DemoPersonasPayload,
  type DemoSellerPersona,
} from "@/lib/demo";

const LANGUAGE_LABELS: Record<string, string> = {
  en: "English",
  hi: "Hindi",
  hinglish: "Hinglish",
};

export function DemoAccountSelector({ role }: { role: "buyer" | "seller" }) {
  const router = useRouter();
  const [personas, setPersonas] = useState<DemoPersonasPayload | null>(null);
  const [loading, setLoading] = useState(false);
  const [signingInEmail, setSigningInEmail] = useState<string | null>(null);

  const enabled = isDemoMode();

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    const load = async () => {
      try {
        setLoading(true);
        const res = await fetch("/api/v1/auth/demo-personas");
        if (res.ok && active) {
          const data = (await res.json()) as DemoPersonasPayload;
          setPersonas(data);
        }
      } catch {
        // Fail quietly if backend unavailable
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    return () => {
      active = false;
    };
  }, [enabled]);

  if (!enabled) {
    return null;
  }

  const handleDemoSignIn = async (email: string) => {
    try {
      setSigningInEmail(email);
      const res = await apiFetch("/api/v1/auth/demo-login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, role }),
      });
      const data = await res.json();
      if (!res.ok) {
        toast.error(data.error?.message || data.detail || "Demo sign in failed");
        return;
      }
      toast.success(`Signed in as ${data.user?.full_name || email}`);
      const fallback = role === "seller" ? "/seller/dashboard" : "/buyer/orders";
      const dest = data.redirect_uri === "/buyer" ? "/buyer/orders" : (data.redirect_uri || fallback);
      router.push(dest);
      router.refresh();
    } catch {
      toast.error("Network error starting demo session");
    } finally {
      setSigningInEmail(null);
    }
  };

  const buyers: DemoBuyerPersona[] = personas?.buyers ?? [];
  const sellers: DemoSellerPersona[] = personas?.sellers ?? [];
  const listCount = role === "buyer" ? buyers.length : sellers.length;

  return (
    <div className="mt-6 pt-5 border-t border-border space-y-3" data-testid="demo-account-selector">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-muted-foreground">
          <Users className="w-3.5 h-3.5" />
          <span>Demo Accounts ({listCount})</span>
        </div>
        <span className="text-[10px] font-mono text-muted-foreground">1-click session</span>
      </div>

      {loading ? (
        <div className="p-3 border border-border rounded-sm text-xs font-mono text-muted-foreground flex items-center gap-2">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          <span>Loading demo personas...</span>
        </div>
      ) : listCount === 0 ? (
        <div className="p-3 border border-border rounded-sm text-[11px] font-mono text-muted-foreground">
          No seeded personas found. Run the demo seed command to populate accounts.
        </div>
      ) : role === "buyer" ? (
        <div className="max-h-60 overflow-y-auto space-y-2 pr-1">
          {buyers.map((b) => {
            const busy = signingInEmail === b.email;
            return (
              <button
                key={b.persona_id}
                type="button"
                disabled={Boolean(signingInEmail)}
                onClick={() => handleDemoSignIn(b.email)}
                className="w-full p-2.5 rounded-sm border border-border bg-background/60 hover:bg-foreground/[0.04] hover:border-foreground/30 transition-colors text-left flex items-center justify-between gap-2 disabled:opacity-50"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-foreground truncate">
                      {b.full_name}
                    </span>
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono border border-border text-muted-foreground">
                      {LANGUAGE_LABELS[b.preferred_language] || b.preferred_language}
                    </span>
                  </div>
                  <p className="text-[11px] font-mono text-muted-foreground truncate mt-0.5">
                    {b.role_summary}
                  </p>
                </div>
                {busy ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0 text-foreground" />
                ) : (
                  <ArrowRight className="w-3.5 h-3.5 shrink-0 text-muted-foreground" />
                )}
              </button>
            );
          })}
        </div>
      ) : (
        <div className="max-h-60 overflow-y-auto space-y-2 pr-1">
          {sellers.map((s) => {
            const busy = signingInEmail === s.email;
            return (
              <button
                key={s.persona_id}
                type="button"
                disabled={Boolean(signingInEmail)}
                onClick={() => handleDemoSignIn(s.email)}
                className="w-full p-2.5 rounded-sm border border-border bg-background/60 hover:bg-foreground/[0.04] hover:border-foreground/30 transition-colors text-left flex items-center justify-between gap-2 disabled:opacity-50"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-foreground truncate">
                      {s.store_name}
                    </span>
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono border border-border text-muted-foreground capitalize">
                      {s.status}
                    </span>
                  </div>
                  <p className="text-[11px] font-mono text-muted-foreground truncate mt-0.5">
                    {s.full_name} &middot; {s.city} &middot; {s.tagline}
                  </p>
                </div>
                {busy ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0 text-foreground" />
                ) : (
                  <ArrowRight className="w-3.5 h-3.5 shrink-0 text-muted-foreground" />
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

