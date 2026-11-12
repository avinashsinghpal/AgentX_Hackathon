"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bell, Check, CheckCheck } from "lucide-react";
import { apiFetch } from "@/lib/api-client";

interface NotificationItem {
  id: string;
  case_id: string | null;
  event_type: string;
  title: string;
  body: string;
  source: string;
  read_at: string | null;
  created_at: string;
}

export function NotificationsBell({ role }: { role: "buyer" | "seller" }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);

  const basePath =
    role === "buyer" ? "/api/v1/buyer/notifications" : "/api/v1/seller/notifications";

  const fetchNotifications = useCallback(async () => {
    try {
      const res = await fetch(basePath);
      if (res.ok) {
        const data = (await res.json()) as {
          unread_count: number;
          items: NotificationItem[];
        };
        setItems(data.items || []);
        setUnreadCount(data.unread_count || 0);
      }
    } catch {
      // Ignore silent background polling failure
    }
  }, [basePath]);

  useEffect(() => {
    fetchNotifications();
    const timer = setInterval(fetchNotifications, 15000);
    return () => clearInterval(timer);
  }, [fetchNotifications]);

  const markRead = async (notificationId: string) => {
    try {
      const res = await apiFetch(`${basePath}/${notificationId}/read`, {
        method: "POST",
      });
      if (res.ok) {
        setItems((prev) =>
          prev.map((it) =>
            it.id === notificationId ? { ...it, read_at: new Date().toISOString() } : it
          )
        );
        setUnreadCount((c) => Math.max(0, c - 1));
      }
    } catch {
      // Non-blocking
    }
  };

  const markAllRead = async () => {
    try {
      const res = await apiFetch(`${basePath}/read-all`, { method: "POST" });
      if (res.ok) {
        const now = new Date().toISOString();
        setItems((prev) => prev.map((it) => ({ ...it, read_at: it.read_at || now })));
        setUnreadCount(0);
      }
    } catch {
      // Non-blocking
    }
  };

  const destinationFor = (item: NotificationItem): string => {
    if (role === "buyer" && item.case_id) {
      return `/buyer/cases/${item.case_id}`;
    }
    if (role === "seller") {
      return "/seller/approvals";
    }
    return "/buyer/cases";
  };

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) void fetchNotifications();
        }}
        aria-label="Notifications"
        data-testid="notifications-bell-btn"
        className="relative w-8 h-8 rounded-sm border border-border bg-background/60 hover:bg-foreground/[0.05] flex items-center justify-center text-muted-foreground hover:text-foreground transition-colors"
      >
        <Bell className="w-4 h-4" />
        {unreadCount > 0 && (
          <span
            data-testid="notifications-unread-badge"
            className="absolute -top-1.5 -right-1.5 min-w-[16px] h-4 px-1 rounded-full bg-foreground text-background text-[10px] font-mono font-bold flex items-center justify-center"
          >
            {unreadCount > 9 ? "9+" : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          data-testid="notifications-dropdown"
          className="fixed md:absolute left-4 right-4 md:left-0 md:right-auto top-16 md:top-10 z-50 md:w-80 rounded-md border border-border bg-card shadow-2xl overflow-hidden"
        >
          <div className="px-3.5 py-2.5 border-b border-border flex items-center justify-between bg-background/60">
            <span className="text-[11px] font-mono uppercase tracking-wider text-foreground">
              Notifications ({unreadCount} unread)
            </span>
            {unreadCount > 0 && (
              <button
                type="button"
                onClick={markAllRead}
                className="text-[10px] font-mono text-muted-foreground hover:text-foreground inline-flex items-center gap-1"
              >
                <CheckCheck className="w-3 h-3" />
                <span>Mark all read</span>
              </button>
            )}
          </div>

          <div className="max-h-72 overflow-y-auto divide-y divide-border/60">
            {items.length === 0 ? (
              <div className="p-4 text-xs font-mono text-muted-foreground text-center">
                No notifications yet.
              </div>
            ) : (
              items.slice(0, 12).map((item) => {
                const unread = !item.read_at;
                return (
                  <div
                    key={item.id}
                    className={`p-3 text-xs font-mono transition-colors ${
                      unread ? "bg-foreground/[0.03]" : "bg-transparent opacity-75"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <Link
                        href={destinationFor(item)}
                        onClick={() => {
                          if (unread) void markRead(item.id);
                          setOpen(false);
                        }}
                        className="font-medium text-foreground hover:underline leading-snug"
                      >
                        {item.title}
                      </Link>
                      {unread && (
                        <button
                          type="button"
                          onClick={() => void markRead(item.id)}
                          aria-label="Mark notification as read"
                          className="text-muted-foreground hover:text-foreground shrink-0 p-0.5"
                        >
                          <Check className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                    <p className="text-[11px] text-muted-foreground mt-1 leading-relaxed">
                      {item.body}
                    </p>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}

