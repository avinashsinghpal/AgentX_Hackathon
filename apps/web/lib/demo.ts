export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

export function isDemoMode(): boolean {
  return process.env.NEXT_PUBLIC_DEMO_MODE === "true";
}

export interface DemoSellerPersona {
  persona_id: string;
  seller_id: string;
  email: string;
  full_name: string;
  store_name: string;
  city: string;
  status: string;
  onboarding_step: number;
  tagline: string;
}

export interface DemoBuyerPersona {
  persona_id: string;
  buyer_id: string;
  email: string;
  full_name: string;
  city: string;
  preferred_language: "en" | "hi" | "hinglish";
  role_summary: string;
  scenario_tags: string[];
}

export interface DemoPersonasPayload {
  demo_mode: boolean;
  sellers: DemoSellerPersona[];
  buyers: DemoBuyerPersona[];
}

export async function fetchDemoModeStatus(): Promise<{
  demo_mode: boolean;
  llm_provider: string;
} | null> {
  if (!isDemoMode()) return null;
  try {
    const res = await fetch("/api/v1/auth/mode");
    if (!res.ok) return null;
    return (await res.json()) as { demo_mode: boolean; llm_provider: string };
  } catch {
    return null;
  }
}
