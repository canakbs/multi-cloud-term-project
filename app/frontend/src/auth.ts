import {
  AccountInfo,
  InteractionRequiredAuthError,
  PublicClientApplication,
} from "@azure/msal-browser";
import { config } from "./config";

export interface AuthSession {
  account: {
    id: string;
    name: string;
    email: string;
  };
  mode: "entra" | "dev";
}

let msalInstance: PublicClientApplication | null = null;
let msalInitPromise: Promise<PublicClientApplication> | null = null;

function getApiScopes(): string[] {
  return [`api://${config.entraClientId}/access_as_user`];
}

function getLoginScopes(): string[] {
  return ["openid", "profile", "email", ...getApiScopes()];
}

async function getMsal(): Promise<PublicClientApplication> {
  if (!config.entraClientId) {
    throw new Error("VITE_ENTRA_CLIENT_ID is not configured.");
  }
  if (!msalInstance) {
    msalInstance = new PublicClientApplication({
      auth: {
        clientId: config.entraClientId,
        authority: `https://login.microsoftonline.com/${config.entraTenantId}`,
        redirectUri: window.location.origin,
      },
      cache: {
        cacheLocation: "sessionStorage",
        storeAuthStateInCookie: false,
      },
    });
  }
  if (!msalInitPromise) {
    msalInitPromise = msalInstance.initialize().then(() => msalInstance!);
  }
  return msalInitPromise;
}

function toSession(account: AccountInfo): AuthSession {
  return {
    account: {
      id: account.localAccountId || account.homeAccountId,
      name: account.name || account.username,
      email: account.username,
    },
    mode: "entra",
  };
}

export async function restoreSession(): Promise<AuthSession | null> {
  if (config.authMode === "dev") {
    return {
      account: {
        id: "dev-user-001",
        name: "Local Dev User",
        email: "dev@notarsiv.local",
      },
      mode: "dev",
    };
  }

  if (!config.entraClientId) {
    return null;
  }

  const msal = await getMsal();
  await msal.handleRedirectPromise();
  const active = msal.getActiveAccount() || msal.getAllAccounts()[0];
  if (!active) {
    return null;
  }
  msal.setActiveAccount(active);
  return toSession(active);
}

export async function signIn(): Promise<AuthSession> {
  if (config.authMode === "dev") {
    return {
      account: {
        id: "dev-user-001",
        name: "Local Dev User",
        email: "dev@notarsiv.local",
      },
      mode: "dev",
    };
  }

  const msal = await getMsal();
  const result = await msal.loginPopup({
    scopes: getLoginScopes(),
    prompt: "select_account",
  });
  if (!result.account) {
    throw new Error("Microsoft sign-in did not return an account.");
  }
  msal.setActiveAccount(result.account);
  return toSession(result.account);
}

export async function signOut(): Promise<void> {
  if (config.authMode === "dev") {
    return;
  }
  const msal = await getMsal();
  const account = msal.getActiveAccount() || msal.getAllAccounts()[0];
  if (account) {
    await msal.logoutPopup({ account });
  }
}

export async function getAccessToken(): Promise<string | null> {
  if (config.authMode === "dev") {
    return null;
  }

  const msal = await getMsal();
  const account = msal.getActiveAccount() || msal.getAllAccounts()[0];
  if (!account) {
    throw new Error("No signed-in Microsoft account.");
  }

  try {
    const response = await msal.acquireTokenSilent({
      account,
      scopes: getApiScopes(),
    });
    return response.accessToken;
  } catch (err) {
    if (err instanceof InteractionRequiredAuthError) {
      const response = await msal.acquireTokenPopup({
        account,
        scopes: getApiScopes(),
      });
      return response.accessToken;
    }
    throw err;
  }
}
