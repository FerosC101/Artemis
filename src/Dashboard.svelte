<script lang="ts">
  import { onMount } from 'svelte';
  import AdminPanel from './AdminPanel.svelte';
  import type { ModelHealth, User } from './types';

  export let apiBase: string;
  export let accessToken: string;
  export let user: User;
  export let onLogout: () => void;
  export let onSessionExpired: () => void;

  let models: ModelHealth[] = [];
  let loading = true;
  let errorMessage = '';
  let showAdminPanel = false;

  $: isAdmin = user.role === 'admin';
  $: roleLabel = isAdmin ? 'Admin' : 'Viewer';
  $: healthyCount = models.filter((model) => model.status === 'healthy').length;
  $: degradedCount = models.filter((model) => model.status === 'degraded').length;
  $: failingCount = models.filter((model) => model.status === 'failing').length;

  async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${apiBase}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${accessToken}`,
        ...(init?.headers ?? {}),
      },
    });

    if (response.status === 401 || response.status === 403) {
      onSessionExpired();
    }

    if (!response.ok) {
      const body = await response.json().catch(() => null) as { detail?: string } | null;
      throw new Error(body?.detail ?? `Request failed (${response.status})`);
    }

    return response.json() as Promise<T>;
  }

  async function loadModels() {
    loading = true;
    errorMessage = '';

    try {
      models = await apiFetch<ModelHealth[]>('/models');
    } catch (error) {
      errorMessage = error instanceof Error ? error.message : 'Could not load models.';
    } finally {
      loading = false;
    }
  }

  function statusClass(status: ModelHealth['status']) {
    return `status-pill status-${status}`;
  }

  function formatPercent(value: number) {
    return `${Math.round(value * 1000) / 10}%`;
  }

  function formatDate(value: string) {
    return new Intl.DateTimeFormat(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(value));
  }

  onMount(() => {
    void loadModels();
  });
</script>

<main class="dashboard-shell">
  <header class="topbar">
    <div class="topbar-brand">
      <div class="brand-mark">A</div>
      <div>
        <p class="eyebrow">Artemis</p>
        <h1>Model monitoring</h1>
      </div>
    </div>

    <div class="account-strip">
      {#if user.picture}
        <img class="avatar" src={user.picture} alt="" />
      {/if}
      <div>
        <strong>{user.name ?? user.email}</strong>
        <p>{user.email}</p>
      </div>
      <span class:role-admin={isAdmin} class="role-badge">{roleLabel}</span>
      <button class="secondary-button" type="button" onclick={onLogout}>Logout</button>
    </div>
  </header>

  <section class="identity-panel" aria-label="Signed in user details">
    <div>
      <span class="section-label">Role</span>
      <strong>{roleLabel}</strong>
    </div>
    <div>
      <span class="section-label">Groups</span>
      {#if user.groups.length}
        <div class="group-list">
          {#each user.groups as group}
            <span>{group}</span>
          {/each}
        </div>
      {:else}
        <strong>No groups returned</strong>
      {/if}
    </div>
    {#if isAdmin}
      <button class="primary-button compact-button" type="button" onclick={() => showAdminPanel = !showAdminPanel}>
        {showAdminPanel ? 'Close Admin Panel' : 'Manage Users'}
      </button>
    {/if}
  </section>

  {#if isAdmin && showAdminPanel}
    <AdminPanel {apiBase} {accessToken} />
  {/if}

  <section class="metric-grid" aria-label="Model status summary">
    <div>
      <span class="section-label">Total models</span>
      <strong>{models.length}</strong>
    </div>
    <div>
      <span class="section-label">Healthy</span>
      <strong>{healthyCount}</strong>
    </div>
    <div>
      <span class="section-label">Degraded</span>
      <strong>{degradedCount}</strong>
    </div>
    <div>
      <span class="section-label">Failing</span>
      <strong>{failingCount}</strong>
    </div>
  </section>

  <section class="workspace">
    <div class="section-heading">
      <div>
        <p class="eyebrow">{isAdmin ? 'Admin view' : 'Viewer view'}</p>
        <h2>{isAdmin ? 'Operations dashboard' : 'Read-only model dashboards'}</h2>
      </div>
      <button class="secondary-button" type="button" onclick={loadModels} disabled={loading}>
        {loading ? 'Refreshing...' : 'Refresh'}
      </button>
    </div>

    {#if isAdmin}
      <div class="admin-actions">
        <span>User provisioning enabled</span>
        <span>Model metric writes enabled</span>
        <span>Admin panel access enabled</span>
      </div>
    {:else}
      <div class="viewer-note">Read-only access: model dashboards are visible, admin actions are hidden.</div>
    {/if}

    {#if errorMessage}
      <div class="message message-error" role="alert">{errorMessage}</div>
    {/if}

    <div class="model-table" role="table" aria-label="Models">
      <div class="model-row model-head" role="row">
        <span>Model</span>
        <span>Status</span>
        <span>Accuracy</span>
        <span>Drift</span>
        <span>Latency p95</span>
        <span>Last checked</span>
      </div>

      {#if loading}
        <div class="empty-state">Loading models...</div>
      {:else if models.length === 0}
        <div class="empty-state">No models available.</div>
      {:else}
        {#each models as model}
          <div class="model-row" role="row">
            <span>
              <strong>{model.name}</strong>
              <small>{model.model_id}</small>
            </span>
            <span><span class={statusClass(model.status)}>{model.status}</span></span>
            <span>{formatPercent(model.accuracy)}</span>
            <span>{model.drift_score.toFixed(3)}</span>
            <span>{Math.round(model.latency_p95_ms)} ms</span>
            <span>{formatDate(model.last_checked)}</span>
          </div>
        {/each}
      {/if}
    </div>
  </section>
</main>
