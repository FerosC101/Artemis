<script lang="ts">
  import { onMount } from 'svelte';

  declare global {
    interface Window {
      google?: {
        accounts?: {
          id?: {
            initialize: (options: { client_id: string; callback: (response: { credential: string }) => void }) => void;
            renderButton: (parent: HTMLElement, options: Record<string, unknown>) => void;
          };
        };
      };
    }
  }

  type User = {
    id: number;
    email: string;
    name: string | null;
    picture: string | null;
    role: 'viewer' | 'admin';
    disabled: boolean;
    has_password: boolean;
    has_google: boolean;
    must_change_password: boolean;
    last_login_at: string | null;
  };

  type TokenResponse = {
    access_token: string;
    token_type: string;
    must_change_password: boolean;
  };

  const apiBase = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000';
  const googleClientId = import.meta.env.VITE_GOOGLE_CLIENT_ID ?? '';
  const features = ['Google sign in', 'JWT session handoff', 'FastAPI-ready frontend'];

  let email = 'test@example.com';
  let password = 'TestPassword123!';
  let loading = false;
  let errorMessage = '';
  let successMessage = '';
  let accessToken = '';
  let currentUser: User | null = null;
  let googleButtonHost: HTMLDivElement | null = null;

  const storageKey = 'artemis.access_token';

  async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${apiBase}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...(init?.headers ?? {}),
      },
    });

    if (!response.ok) {
      const body = await response.json().catch(() => null) as { detail?: string } | null;
      throw new Error(body?.detail ?? `Request failed (${response.status})`);
    }

    return response.json() as Promise<T>;
  }

  function persistToken(token: string) {
    accessToken = token;
    localStorage.setItem(storageKey, token);
  }

  function clearSession() {
    accessToken = '';
    currentUser = null;
    localStorage.removeItem(storageKey);
  }

  async function refreshMe(token = accessToken) {
    if (!token) {
      return;
    }

    const response = await fetch(`${apiBase}/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    });

    if (!response.ok) {
      throw new Error('Session expired. Please sign in again.');
    }

    currentUser = (await response.json()) as User;
  }

  async function signInWithPassword() {
    loading = true;
    errorMessage = '';
    successMessage = '';

    try {
      const response = await apiFetch<TokenResponse>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });

      persistToken(response.access_token);
      successMessage = response.must_change_password
        ? 'Signed in. Please change your temporary password.'
        : 'Signed in successfully.';
      await refreshMe(response.access_token);
    } catch (error) {
      errorMessage = error instanceof Error ? error.message : 'Sign in failed.';
    } finally {
      loading = false;
    }
  }

  function handlePasswordSubmit(event: SubmitEvent) {
    event.preventDefault();
    void signInWithPassword();
  }

  async function signInWithGoogleCredential(credential: string) {
    loading = true;
    errorMessage = '';
    successMessage = '';

    try {
      const response = await apiFetch<TokenResponse>('/auth/google/id-token', {
        method: 'POST',
        body: JSON.stringify({ credential }),
      });

      persistToken(response.access_token);
      successMessage = 'Google sign-in complete.';
      await refreshMe(response.access_token);
    } catch (error) {
      errorMessage = error instanceof Error ? error.message : 'Google sign-in failed.';
    } finally {
      loading = false;
    }
  }

  async function loadGoogleIdentityServices() {
    if (!googleClientId || !googleButtonHost || typeof window === 'undefined') {
      return;
    }

    if (!window.google) {
      await new Promise<void>((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'https://accounts.google.com/gsi/client';
        script.async = true;
        script.defer = true;
        script.onload = () => resolve();
        script.onerror = () => reject(new Error('Google Identity Services could not be loaded.'));
        document.head.appendChild(script);
      });
    }

    if (!window.google?.accounts?.id) {
      throw new Error('Google Identity Services is unavailable.');
    }

    window.google.accounts.id.initialize({
      client_id: googleClientId,
      callback: ({ credential }) => {
        void signInWithGoogleCredential(credential);
      },
    });

    googleButtonHost.innerHTML = '';
    window.google.accounts.id.renderButton(googleButtonHost, {
      theme: 'outline',
      size: 'large',
      width: 360,
      text: 'continue_with',
      shape: 'rectangular',
    });
  }

  function logout() {
    clearSession();
    successMessage = 'Signed out.';
  }

  onMount(() => {
    const savedToken = localStorage.getItem(storageKey);
    if (savedToken) {
      persistToken(savedToken);
      void refreshMe(savedToken).catch(() => clearSession());
    }

    void loadGoogleIdentityServices().catch((error) => {
      errorMessage = error instanceof Error ? error.message : 'Could not load Google sign-in.';
    });
  });

  const joinFeatures = features.join(' · ');
</script>

<svelte:head>
  <title>Artemis Sign In</title>
</svelte:head>

<main class="shell">
  <section class="card" aria-label="Login panel">
    <div class="brand">
      <div class="brand-mark">A</div>
      <div>
        <p class="eyebrow">Secure access</p>
        <h1>{currentUser ? `Welcome, ${currentUser.name ?? currentUser.email}` : 'Sign in to continue'}</h1>
      </div>
    </div>

    <p class="subtitle">{joinFeatures}</p>

    {#if currentUser}
      <div class="session-banner">
        <div>
          <strong>{currentUser.email}</strong>
          <p>{currentUser.role} · JWT session active</p>
        </div>
        <button class="secondary-button" type="button" onclick={logout}>Logout</button>
      </div>
    {/if}

    {#if errorMessage}
      <div class="message message-error" role="alert">{errorMessage}</div>
    {/if}

    {#if successMessage}
      <div class="message message-success" role="status">{successMessage}</div>
    {/if}

    <form class="login-form" onsubmit={handlePasswordSubmit}>
      <label class="field">
        <span>Email</span>
        <input bind:value={email} type="email" name="email" placeholder="Enter your email" autocomplete="email" />
      </label>

      <label class="field">
        <span>Password</span>
        <input bind:value={password} type="password" name="password" placeholder="Enter your password" autocomplete="current-password" />
      </label>

      <div class="actions">
        <button class="primary-button" type="submit" disabled={loading}>
          {loading ? 'Signing in…' : 'Sign in with password'}
        </button>
      </div>
    </form>

    <div class="divider" aria-hidden="true">
      <span></span>
      <span>or</span>
      <span></span>
    </div>

    {#if googleClientId}
      <div class="google-block">
        <div class="google-button-host" bind:this={googleButtonHost}></div>
        <p class="hint">Google SSO verifies the ID token in FastAPI and returns the same JWT session.</p>
      </div>
    {:else}
      <button class="google-button" type="button" disabled>
        <span class="google-icon" aria-hidden="true">G</span>
        Set VITE_GOOGLE_CLIENT_ID to enable Google sign-in
      </button>
    {/if}
  </section>
</main>

<svelte:window onkeydown={(event) => {
  if (event.key === 'Escape') {
    errorMessage = '';
    successMessage = '';
  }
}} />
