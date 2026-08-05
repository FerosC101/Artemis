<script lang="ts">
  const features = ['Google sign in', 'JWT session handoff', 'FastAPI-ready frontend'];
</script>

<svelte:head>
  <title>GCash-style Login</title>
</svelte:head>

<main class="shell">
  <section class="card" aria-label="Login panel">
    <div class="brand">
      <div class="brand-mark">G</div>
      <div>
        <p class="eyebrow">Secure access</p>
        <h1>Sign in to continue</h1>
      </div>
    </div>

    <form class="login-form">
      <label class="field">
        <span>Username</span>
        <input type="text" name="username" placeholder="Enter your username" autocomplete="username" />
      </label>

      <label class="field">
        <span>Password</span>
        <input type="password" name="password" placeholder="Enter your password" autocomplete="current-password" />
      </label>

      <div class="actions">
        <button class="primary-button" type="button">Sign in</button>
        <button class="google-button" type="button">
          <span class="google-icon" aria-hidden="true">G</span>
          Continue with Google
        </button>
      </div>
    </form>
  </section>
</main>
