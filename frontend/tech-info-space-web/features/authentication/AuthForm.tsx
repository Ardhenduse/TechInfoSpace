"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { BookOpen, UserCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import {
  selectAuthError,
  selectAuthLoading,
  selectIsAuthenticated,
} from "@/store/selectors/authSelectors";
import { clearAuthError } from "@/store/slices/authSlice";
import { loginThunk, registerThunk } from "@/store/thunks/authThunks";

interface AuthFormProps {
  mode: "login" | "register";
}

const DEV_QUICK_LOGIN_USERS = [
  {
    full_name: "Dev Admin",
    email: "dev.admin@techinfospace.dev",
    role_label: "System Admin",
    isAdmin: true,
  },
  {
    full_name: "Dev Editor",
    email: "dev.editor@techinfospace.dev",
    role_label: "Editor",
    isAdmin: false,
  },
  {
    full_name: "Dev Contributor",
    email: "dev.contributor@techinfospace.dev",
    role_label: "Contributor",
    isAdmin: false,
  },
  {
    full_name: "Dev Viewer",
    email: "dev.viewer@techinfospace.dev",
    role_label: "Viewer",
    isAdmin: false,
  },
] as const;

export function AuthForm({ mode }: AuthFormProps) {
  const router = useRouter();
  const dispatch = useAppDispatch();
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const isLoading = useAppSelector(selectAuthLoading);
  const error = useAppSelector(selectAuthError);

  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");

  const isDevQuickLoginEnabled =
    mode === "login" && process.env.NODE_ENV !== "production";

  useEffect(() => {
    dispatch(clearAuthError());
  }, [dispatch, mode]);

  useEffect(() => {
    if (isAuthenticated) {
      router.replace("/dashboard");
    }
  }, [isAuthenticated, router]);

  const handleDevLogin = async (devEmail: string) => {
    await dispatch(loginThunk({ email: devEmail, password: "DevUser123!" }));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (mode === "login") {
      await dispatch(loginThunk({ email, password }));
    } else {
      await dispatch(
        registerThunk({
          email,
          username,
          full_name: fullName,
          password,
        }),
      );
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-12 dark:bg-slate-950">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto mb-2 flex h-11 w-11 items-center justify-center rounded-xl bg-blue-600 text-white">
            <BookOpen className="h-5 w-5" />
          </div>
          <CardTitle>{mode === "login" ? "Sign in to TechInfoSpace" : "Create your account"}</CardTitle>
          <CardDescription>
            {mode === "login"
              ? "Access your local knowledge base and Rovo AI assistant."
              : "Register a workspace account backed by TechInfoSpaceDB."}
          </CardDescription>
        </CardHeader>

        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                    Full name
                  </label>
                  <Input
                    required
                    minLength={2}
                    placeholder="Ada Lovelace"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                    Username
                  </label>
                  <Input
                    required
                    minLength={3}
                    placeholder="ada.lovelace"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                  />
                </div>
              </>
            )}

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                Email address
              </label>
              <Input
                type="email"
                required
                placeholder="you@techinfospace.local"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                Password
              </label>
              <Input
                type="password"
                required
                minLength={mode === "register" ? 8 : 1}
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/60 dark:text-red-300"
              >
                {error}
              </div>
            )}

            <Button type="submit" className="w-full" disabled={isLoading}>
              {isLoading
                ? "Please wait..."
                : mode === "login"
                  ? "Sign in"
                  : "Create account"}
            </Button>
          </form>

          {isDevQuickLoginEnabled && (
            <div className="mt-6 border-t border-slate-200 pt-4 dark:border-slate-800">
              <div className="mb-2.5 flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  <UserCheck className="h-3.5 w-3.5 text-blue-600" />
                  Development Quick Login
                </span>
                <Badge variant="warning" className="text-[10px]">
                  Dev Only
                </Badge>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {DEV_QUICK_LOGIN_USERS.map((devUser) => (
                  <Button
                    key={devUser.email}
                    type="button"
                    variant="outline"
                    disabled={isLoading}
                    onClick={() => void handleDevLogin(devUser.email)}
                    className="h-auto flex-col items-start gap-0.5 px-3 py-2 text-left"
                  >
                    <div className="flex w-full items-center justify-between gap-2">
                      <span className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100">
                        {devUser.full_name}
                      </span>
                      <Badge
                        variant={devUser.isAdmin ? "success" : "default"}
                        className="shrink-0 text-[10px]"
                      >
                        {devUser.role_label}
                      </Badge>
                    </div>
                    <span className="w-full truncate text-[11px] font-normal text-slate-500 dark:text-slate-400">
                      {devUser.email}
                    </span>
                  </Button>
                ))}
              </div>
            </div>
          )}

          <p className="mt-5 text-center text-xs text-slate-500 dark:text-slate-400">
            {mode === "login" ? (
              <>
                Need an account?{" "}
                <Link href="/register" className="font-medium text-blue-600 hover:underline">
                  Create one
                </Link>
              </>
            ) : (
              <>
                Already registered?{" "}
                <Link href="/login" className="font-medium text-blue-600 hover:underline">
                  Sign in
                </Link>
              </>
            )}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
