export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

export function isDemoMode(): boolean {
  return process.env.NEXT_PUBLIC_DEMO_MODE === "true";
}

export function getDemoCredentials(
  role: "buyer" | "seller"
): { email: string; password: string } | null {
  if (process.env.NEXT_PUBLIC_DEMO_MODE !== "true") {
    return null;
  }
  if (role === "buyer") {
    return {
      email: "buyer@example.com",
      password: "Password123!",
    };
  }
  return {
    email: "seller@store.com",
    password: "Password123!",
  };
}
