"use client";

import React from "react";
import { isDemoMode } from "@/lib/demo";

export function DemoFooterLabel({ className = "" }: { className?: string }) {
  if (!isDemoMode()) {
    return null;
  }

  return (
    <div
      data-testid="demo-environment-label"
      className={`inline-flex items-center gap-2 text-[11px] font-mono text-muted-foreground tracking-wide select-none ${className}`}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-muted-foreground/70" aria-hidden="true" />
      <span>Demo environment</span>
    </div>
  );
}

