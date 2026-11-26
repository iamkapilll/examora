"use client";

import Link from "next/link";
import { ArrowRight, LoaderCircle, LockKeyhole } from "lucide-react";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { toast } from "sonner";

import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiRequest, type User } from "@/lib/api";
import { homeForRole } from "@/lib/auth-redirect";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const { refresh } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isRegister = mode === "register";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const formData = new FormData(event.currentTarget);
    const payload = Object.fromEntries(formData.entries());

    try {
      if (isRegister) {
        await apiRequest<User>("/api/v1/auth/register", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        toast.success("Your student account is ready. Sign in to continue.");
        router.push("/login?registered=1");
        return;
      }
      await apiRequest<User>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const user = await refresh();
      toast.success(`Welcome back, ${user.full_name.split(" ")[0]}.`);
      router.replace(homeForRole(user.role));
    } catch (requestError) {
      const message =
        requestError instanceof Error
          ? requestError.message
          : "We couldn't complete your request. Please try again.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="space-y-5" onSubmit={handleSubmit}>
      {isRegister && (
        <div className="space-y-2">
          <Label htmlFor="full_name">Full name</Label>
          <Input
            id="full_name"
            name="full_name"
            autoComplete="name"
            placeholder="Alex Morgan"
            minLength={2}
            maxLength={120}
            required
            disabled={busy}
          />
        </div>
      )}
      <div className="space-y-2">
        <Label htmlFor="email">Email address</Label>
        <Input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          placeholder="you@example.com"
          maxLength={320}
          required
          disabled={busy}
        />
      </div>
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <Label htmlFor="password">Password</Label>
          {!isRegister && <span className="text-[11px] text-muted-foreground">Use your account password</span>}
        </div>
        <Input
          id="password"
          name="password"
          type="password"
          autoComplete={isRegister ? "new-password" : "current-password"}
          minLength={isRegister ? 12 : 1}
          maxLength={128}
          required
          disabled={busy}
        />
        {isRegister && (
          <p className="text-xs text-muted-foreground">At least 12 characters. Keep it private.</p>
        )}
      </div>
      {error && (
        <p className="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2.5 text-sm text-destructive" role="alert">
          {error}
        </p>
      )}
      <Button type="submit" className="h-11 w-full" disabled={busy}>
        {busy ? (
          <>
            <LoaderCircle className="animate-spin" aria-hidden="true" /> Please wait
          </>
        ) : (
          <>
            {isRegister ? "Create student account" : "Sign in"}
            <ArrowRight aria-hidden="true" />
          </>
        )}
      </Button>
      <p className="text-center text-xs text-muted-foreground">
        {isRegister ? "Already have an account?" : "New to Examora?"}{" "}
        <Link className="font-medium text-foreground underline-offset-4 hover:underline" href={isRegister ? "/login" : "/register"}>
          {isRegister ? "Sign in" : "Create an account"}
        </Link>
      </p>
      <div className="flex items-center justify-center gap-2 border-t pt-4 text-[11px] text-muted-foreground">
        <LockKeyhole size={13} aria-hidden="true" />
        Protected with secure, HttpOnly sessions
      </div>
    </form>
  );
}
