<script lang="ts">
  import { onMount } from 'svelte';
  import type { User } from './types';

  export let apiBase: string;
  export let accessToken: string;

  let users: User[] = [];
  let loading = true;
  let saving = false;
  let errorMessage = '';
  let successMessage = '';
  let email = '';
  let name = '';
  let role: User['role'] = 'viewer';
  let initialPassword = '';

  async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${apiBase}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${accessToken}`,
        ...(init?.headers ?? {}),
      },
    });

    if (!response.ok) {
      const body = await response.json().catch(() => null) as { detail?: string } | null;
      throw new Error(body?.detail ?? `Request failed (${response.status})`);
    }

    return response.json() as Promise<T>;
  }

  async function loadUsers() {
    loading = true;
    errorMessage = '';

    try {
      users = await apiFetch<User[]>('/admin/users');
    } catch (error) {
      errorMessage = error instanceof Error ? error.message : 'Could not load users.';
    } finally {
      loading = false;
    }
  }

  async function createUser() {
    saving = true;
    errorMessage = '';
    successMessage = '';

    try {
      await apiFetch<User>('/admin/users', {
        method: 'POST',
        body: JSON.stringify({
          email,
          name: name || null,
          role,
          initial_password: initialPassword || null,
        }),
      });
      successMessage = 'User created.';
      email = '';
      name = '';
      role = 'viewer';
      initialPassword = '';
      await loadUsers();
    } catch (error) {
      errorMessage = error instanceof Error ? error.message : 'Could not create user.';
    } finally {
      saving = false;
    }
  }

  function handleSubmit(event: SubmitEvent) {
    event.preventDefault();
    void createUser();
  }

  onMount(() => {
    void loadUsers();
  });
</script>

<section class="admin-panel" aria-label="Admin panel">
  <div class="section-heading">
    <div>
      <p class="eyebrow">Admin panel</p>
      <h2>User provisioning</h2>
    </div>
    <button class="secondary-button" type="button" onclick={loadUsers} disabled={loading}>
      {loading ? 'Loading...' : 'Reload Users'}
    </button>
  </div>

  {#if errorMessage}
    <div class="message message-error" role="alert">{errorMessage}</div>
  {/if}

  {#if successMessage}
    <div class="message message-success" role="status">{successMessage}</div>
  {/if}

  <form class="admin-form" onsubmit={handleSubmit}>
    <label class="field">
      <span>Email</span>
      <input bind:value={email} type="email" required placeholder="user@company.com" autocomplete="off" />
    </label>

    <label class="field">
      <span>Name</span>
      <input bind:value={name} type="text" placeholder="Optional display name" autocomplete="off" />
    </label>

    <label class="field">
      <span>Role</span>
      <select bind:value={role}>
        <option value="viewer">Viewer</option>
        <option value="admin">Admin</option>
      </select>
    </label>

    <label class="field">
      <span>Temporary password</span>
      <input bind:value={initialPassword} type="password" minlength="12" placeholder="Optional" autocomplete="new-password" />
    </label>

    <button class="primary-button compact-button" type="submit" disabled={saving}>
      {saving ? 'Creating...' : 'Create User'}
    </button>
  </form>

  <div class="user-list" aria-label="Provisioned users">
    {#if loading}
      <div class="empty-state">Loading users...</div>
    {:else if users.length === 0}
      <div class="empty-state">No users provisioned.</div>
    {:else}
      {#each users as user}
        <div class="user-row">
          <div>
            <strong>{user.name ?? user.email}</strong>
            <p>{user.email}</p>
          </div>
          <span class:role-admin={user.role === 'admin'} class="role-badge">
            {user.role === 'admin' ? 'Admin' : 'Viewer'}
          </span>
          <span>{user.disabled ? 'Disabled' : 'Active'}</span>
        </div>
      {/each}
    {/if}
  </div>
</section>
