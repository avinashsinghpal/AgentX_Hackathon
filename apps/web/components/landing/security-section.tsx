"use client";

import { useEffect, useState, useRef } from "react";
import { ShieldCheck, KeyRound, CopySlash, SlidersHorizontal, ScrollText } from "lucide-react";

const safeguards = [
  {
    icon: ShieldCheck,
    title: "Policy-First Determinism",
    subtitle: "Zero LLM hallucinations on rules",
    description: "Eligibility, return windows, damage claims, and refund amounts are evaluated by strict deterministic code. The AI model never decides policy or alters amounts.",
    image: "/images/isolated.jpg",
    metric: "100%",
    metricLabel: "Code-governed decision accuracy",
  },
  {
    icon: KeyRound,
    title: "Server-Side Scope Injection",
    subtitle: "Hard identity boundaries",
    description: "Buyer identity, allowed order IDs, and tenant boundaries are injected server-side. The agent cannot query, infer, or touch another customer's orders.",
    image: "/images/permissions.jpg",
    metric: "0",
    metricLabel: "Cross-tenant data leakage",
  },
  {
    icon: CopySlash,
    title: "Duplicate & Race Condition Blocking",
    subtitle: "Idempotent resolution keys",
    description: "Each complaint item acquires an idempotent lock. Concurrent or repeated claims on the same order item are blocked automatically.",
    image: "/images/encrypted.jpg",
    metric: "Atomic",
    metricLabel: "Idempotent action verification",
  },
  {
    icon: SlidersHorizontal,
    title: "Configurable Approval Gates",
    subtitle: "Seller retains full authority",
    description: "Claims above your autonomous refund ceiling or flagged with ambiguous evidence require one-click merchant approval in your dashboard.",
    image: "/images/permissions.jpg",
    metric: "Custom",
    metricLabel: "Merchant spending thresholds",
  },
  {
    icon: ScrollText,
    title: "Hash-Chained Audit Trail",
    subtitle: "Verifiable record of every step",
    description: "Every tool call, carrier scan timestamp, policy evaluation branch, and issued action is recorded in a tamper-evident HMAC-SHA256 hash chain.",
    image: "/images/audit.jpg",
    metric: "HMAC-SHA256",
    metricLabel: "Cryptographic tamper-evidence",
  },
];

const architecturalGuarantees = [
  "Deterministic Rule Evaluation",
  "Zero LLM Policy Authority",
  "Idempotent Action Execution",
  "Scoped Data Access",
  "Tamper-Evident Audit Trail",
];

export function SecuritySection() {
  const [isVisible, setIsVisible] = useState(false);
  const [activeSafeguard, setActiveSafeguard] = useState(0);
  const sectionRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) setIsVisible(true);
      },
      { threshold: 0.1 }
    );

    if (sectionRef.current) observer.observe(sectionRef.current);
    return () => observer.disconnect();
  }, []);

  return (
    <section id="security" ref={sectionRef} className="relative py-24 lg:py-32 overflow-hidden border-t border-foreground/10">
      <div className="max-w-[1400px] mx-auto px-6 lg:px-12">
        {/* Header */}
        <div className="mb-16">
          <span
            className={`inline-flex items-center gap-4 text-sm font-mono text-muted-foreground mb-6 transition-all duration-700 ${
              isVisible ? "opacity-100" : "opacity-0"
            }`}
          >
            <span className="w-12 h-px bg-foreground/20" />
            Trust &amp; Safeguards
          </span>

          <h2
            className={`text-5xl md:text-6xl lg:text-[100px] font-display tracking-tight leading-[0.92] mb-6 transition-all duration-1000 ${
              isVisible ? "opacity-100 translate-y-0" : "opacity-0 translate-y-8"
            }`}
          >
            Autonomous,
            <br />
            <span className="text-muted-foreground">never unconstrained.</span>
          </h2>

          <p
            className={`text-lg lg:text-xl text-muted-foreground leading-relaxed max-w-2xl transition-all duration-1000 delay-100 ${
              isVisible ? "opacity-100" : "opacity-0"
            }`}
          >
            Autonomous execution without safety boundaries is a liability. SellerResolve pairs LLM conversational reasoning with deterministic guardrails.
          </p>
        </div>

        {/* Safeguards Grid */}
        <div className="grid lg:grid-cols-12 gap-8 items-stretch">
          {/* Showcase Visual Card */}
          <div
            className={`lg:col-span-7 relative p-8 lg:p-12 border border-foreground/10 bg-foreground/[0.015] rounded-sm min-h-[440px] flex flex-col justify-between overflow-hidden transition-all duration-700 ${
              isVisible ? "opacity-100 translate-y-0" : "opacity-0 translate-y-8"
            }`}
          >
            {/* Dynamic feature image cross-fade on right side */}
            <div className="absolute inset-0 pointer-events-none items-center justify-end hidden lg:flex overflow-hidden">
              {safeguards.map((item, index) => (
                <img
                  key={item.title}
                  src={item.image}
                  alt={item.title}
                  className="absolute h-[85%] w-[65%] object-contain object-right transition-opacity duration-700 ease-out"
                  style={{ opacity: activeSafeguard === index ? 0.75 : 0 }}
                />
              ))}
              <div className="absolute inset-0 bg-gradient-to-r from-background via-background/60 to-transparent pointer-events-none" />
            </div>

            <div className="relative z-10 max-w-md">
              <span className="font-mono text-xs uppercase tracking-widest text-muted-foreground block mb-6">
                Active safeguard &bull; {safeguards[activeSafeguard].subtitle}
              </span>

              <div className="mb-6">
                <span className="text-6xl lg:text-7xl font-display text-foreground block">
                  {safeguards[activeSafeguard].metric}
                </span>
                <span className="text-xs font-mono text-muted-foreground mt-2 block">
                  {safeguards[activeSafeguard].metricLabel}
                </span>
              </div>

              <h3 className="text-2xl font-display text-foreground mb-3">
                {safeguards[activeSafeguard].title}
              </h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {safeguards[activeSafeguard].description}
              </p>
            </div>

            {/* Architectural Guarantees Tags */}
            <div className="relative z-10 pt-6 mt-6 border-t border-foreground/10 flex flex-wrap gap-2">
              {architecturalGuarantees.map((item) => (
                <span
                  key={item}
                  className="px-2.5 py-1 border border-foreground/10 bg-foreground/[0.02] text-xs font-mono text-muted-foreground rounded-sm"
                >
                  {item}
                </span>
              ))}
            </div>
          </div>

          {/* Interactive Safeguards Selector Stack */}
          <div className="lg:col-span-5 flex flex-col justify-between gap-3">
            {safeguards.map((item, index) => {
              const Icon = item.icon;
              const isActive = activeSafeguard === index;
              return (
                <button
                  key={item.title}
                  type="button"
                  onClick={() => setActiveSafeguard(index)}
                  onMouseEnter={() => setActiveSafeguard(index)}
                  className={`text-left p-5 border rounded-sm transition-all duration-300 cursor-pointer flex-1 ${
                    isActive
                      ? "border-foreground/40 bg-foreground/[0.04]"
                      : "border-foreground/10 hover:border-foreground/20 bg-foreground/[0.01]"
                  }`}
                >
                  <div className="flex items-start gap-4">
                    <div
                      className={`shrink-0 w-9 h-9 rounded-sm flex items-center justify-center border transition-colors ${
                        isActive
                          ? "border-foreground bg-foreground text-background"
                          : "border-foreground/20 text-muted-foreground"
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                    </div>
                    <div>
                      <h4 className="font-medium text-sm text-foreground mb-0.5">{item.title}</h4>
                      <p className="text-xs text-muted-foreground">{item.subtitle}</p>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
