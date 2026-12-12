/**
 * Cognito sign-in with the authorization code flow + PKCE (no client secret in the browser).
 * Passwords, MFA, email verification and password recovery are all handled by Cognito's
 * managed login pages; this app only receives tokens.
 */
import { User, UserManager, WebStorageStateStore } from "oidc-client-ts";

const env = import.meta.env;

export const authConfigured = Boolean(env.VITE_COGNITO_AUTHORITY && env.VITE_COGNITO_CLIENT_ID);

export const userManager = new UserManager({
  authority: env.VITE_COGNITO_AUTHORITY ?? "",
  client_id: env.VITE_COGNITO_CLIENT_ID ?? "",
  redirect_uri: env.VITE_REDIRECT_URI ?? `${window.location.origin}/auth/callback`,
  response_type: "code",
  scope: "openid email profile",
  automaticSilentRenew: true,
  // Session storage: tokens are cleared when the tab closes.
  userStore: new WebStorageStateStore({ store: window.sessionStorage }),
});

export const CALLBACK_PATH = new URL(
  env.VITE_REDIRECT_URI ?? `${window.location.origin}/auth/callback`,
).pathname;

export function signIn(): Promise<void> {
  return userManager.signinRedirect();
}

export async function signOut(): Promise<void> {
  await userManager.removeUser();
  // Cognito has no standard end-session endpoint; use its /logout URL.
  const domain = env.VITE_COGNITO_DOMAIN;
  const logoutUri = env.VITE_LOGOUT_URI ?? `${window.location.origin}/`;
  if (domain) {
    const url = new URL("/logout", domain);
    url.searchParams.set("client_id", env.VITE_COGNITO_CLIENT_ID ?? "");
    url.searchParams.set("logout_uri", logoutUri);
    window.location.assign(url.toString());
  } else {
    window.location.assign(logoutUri);
  }
}

let callbackOnce: Promise<unknown> | null = null;

/**
 * Finish the Cognito redirect exactly once. React runs effects twice in development
 * (StrictMode); a second call would fail because the one-time sign-in state is used up.
 */
export function completeSignIn(): Promise<unknown> {
  callbackOnce ??= userManager.signinRedirectCallback();
  return callbackOnce;
}

export async function currentUser(): Promise<User | null> {
  const user = await userManager.getUser();
  return user && !user.expired ? user : null;
}
