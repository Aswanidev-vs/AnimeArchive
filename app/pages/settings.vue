<template>
  <div class="settings">
    <PageHeader
      kicker="Archive / Settings"
      title="Settings"
      description="Storage, appearance and the people who keep this archive"
    />

    <div class="settings__grid">
      <section class="panel card">
        <header class="card__head">
          <h2 class="card__title">Account</h2>
          <span class="label">{{ sessionUser ? sessionUser.username : 'Not signed in' }}</span>
        </header>

        <form v-if="!sessionUser" class="signin" @submit.prevent="signIn">
          <div class="signin__members">
            <span class="label">Member</span>
            <button type="button" class="btn btn--sm btn--ghost" @click="username = 'haruki'">Haruki</button>
            <button type="button" class="btn btn--sm btn--ghost" @click="username = 'miyu'">Miyu</button>
          </div>
          <label class="signin__field">
            <span class="label">Username</span>
            <input v-model="username" class="field" autocomplete="username" required />
          </label>
          <label class="signin__field">
            <span class="label">Password</span>
            <PasswordField
              id="signin-password"
              v-model="password"
              name="password"
              autocomplete="current-password"
              required
            />
          </label>
          <p v-if="authError" class="form-error" role="alert">{{ authError }}</p>
          <button type="submit" class="btn btn--primary signin__submit" :disabled="busy">
            <LogIn :size="15" />
            Sign in
          </button>
          <p class="card__note">Each member signs in with their own account, then connects their own Google Drive below.</p>
        </form>

        <div v-else class="rows">
          <div class="row">
            <span class="row__key">Signed in as</span>
            <span class="row__val">{{ sessionUser.username }}</span>
          </div>
          <div class="row">
            <span class="row__key">Session</span>
            <span class="row__val row__val--inline">
              <span class="dot" />
              Active
              <button type="button" class="btn btn--sm btn--ghost" @click="signOut">
                <LogOut :size="14" />
                Sign out
              </button>
            </span>
          </div>
        </div>

        <div v-if="sessionUser" class="profile-section api-section">
          <h3 class="api-section__title">Profile photo</h3>
          <div class="profile-section__row">
            <span class="profile-photo" aria-hidden="true">
              <img v-if="profileAvatar" :src="profileAvatar" alt="" @error="markProfileAvatarFailed" />
              <span v-else>{{ profileInitial }}</span>
            </span>
            <div class="profile-section__body">
              <p class="profile-section__name">{{ profileDisplayName }}</p>
              <p id="profile-photo-hint" class="card__note">
                Shown with your collaborator avatar in the header. Uploaded to the archive media
                volume — never to Google Drive. JPG, PNG, WebP or GIF up to 5 MB.
              </p>
              <input
                ref="avatarInput"
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                hidden
                @change="onAvatarPick"
              />
              <div class="profile-section__actions">
                <button
                  type="button"
                  class="btn btn--sm btn--primary"
                  :disabled="avatarSaving"
                  :aria-describedby="profilePhotoDescribedBy"
                  @click="openAvatarPicker"
                >
                  <Camera :size="14" aria-hidden="true" />
                  {{ avatarSaving ? 'Saving…' : profileAvatar ? 'Change photo' : 'Upload photo' }}
                </button>
                <button
                  v-if="profileAvatar"
                  type="button"
                  class="btn btn--sm btn--ghost btn--danger"
                  :disabled="avatarSaving"
                  @click="removeAvatar"
                >
                  <Trash2 :size="14" aria-hidden="true" />
                  Remove
                </button>
              </div>
              <p v-if="avatarNotice" class="form-note" role="status">{{ avatarNotice }}</p>
              <p v-if="avatarError" id="profile-photo-error" class="form-error" role="alert">
                {{ avatarError }}
              </p>
            </div>
          </div>
        </div>

        <form v-if="sessionUser" class="password-form api-section" @submit.prevent="changePassword">
          <h3 class="api-section__title">Change password</h3>
          <label class="password-form__field">
            <span class="label">Current password</span>
            <PasswordField
              id="password-current"
              v-model="currentPassword"
              name="current-password"
              autocomplete="current-password"
              :disabled="passwordSaving"
              :aria-invalid="passwordFieldErrors.currentPassword"
              :aria-describedby="passwordError && passwordFieldErrors.currentPassword ? 'password-change-error' : undefined"
              required
            />
          </label>
          <label class="password-form__field">
            <span class="label">New password</span>
            <PasswordField
              id="password-new"
              v-model="newPassword"
              name="new-password"
              autocomplete="new-password"
              :disabled="passwordSaving"
              :aria-invalid="passwordFieldErrors.newPassword"
              :aria-describedby="passwordError && passwordFieldErrors.newPassword ? 'password-change-error' : undefined"
              required
            />
          </label>
          <label class="password-form__field">
            <span class="label">Confirm new password</span>
            <PasswordField
              id="password-confirm"
              v-model="confirmPassword"
              name="confirm-password"
              autocomplete="new-password"
              :disabled="passwordSaving"
              :aria-invalid="passwordFieldErrors.confirmPassword"
              :aria-describedby="passwordError && passwordFieldErrors.confirmPassword ? 'password-change-error' : undefined"
              required
            />
          </label>
          <p v-if="passwordNotice" class="form-note" role="status">{{ passwordNotice }}</p>
          <p v-if="passwordError" id="password-change-error" class="form-error" role="alert">
            {{ passwordError }}
          </p>
          <button
            type="submit"
            class="btn btn--primary password-form__submit"
            :disabled="passwordSaving || !passwordFilled"
          >
            <KeyRound :size="15" aria-hidden="true" />
            {{ passwordSaving ? 'Updating…' : 'Change password' }}
          </button>
        </form>
      </section>

      <section class="panel card">
        <header class="card__head">
          <h2 class="card__title">Appearance</h2>
        </header>
        <div class="row row--stack">
          <span class="row__key">Theme</span>
          <div class="theme-modes" role="radiogroup" aria-label="Theme">
            <button
              v-for="(option, index) in themeOptions"
              :key="option.value"
              type="button"
              role="radio"
              class="theme-mode"
              :class="{ 'is-on': mode === option.value }"
              :aria-checked="mode === option.value"
              :tabindex="mode === option.value ? 0 : -1"
              :ref="(el) => setThemeModeButtonRef(el, index)"
              @click="setMode(option.value)"
              @keydown="onThemeModeKeydown($event, index)"
            >
              <component :is="option.icon" :size="15" aria-hidden="true" />
              {{ option.label }}
            </button>
          </div>
        </div>
        <div v-if="mode === 'custom'" class="theme-custom">
          <label class="theme-custom__field" for="custom-accent">
            <span class="label">Accent</span>
            <input
              id="custom-accent"
              class="theme-custom__color"
              type="color"
              :value="custom.accent"
              @input="onCustomAccentInput"
            />
          </label>
          <div class="theme-custom__base" role="group" aria-label="Custom theme base">
            <button
              type="button"
              class="btn btn--sm"
              :class="{ 'is-on': custom.base === 'dark' }"
              :aria-pressed="custom.base === 'dark'"
              @click="setCustomBase('dark')"
            >
              Dark base
            </button>
            <button
              type="button"
              class="btn btn--sm"
              :class="{ 'is-on': custom.base === 'light' }"
              :aria-pressed="custom.base === 'light'"
              @click="setCustomBase('light')"
            >
              Light base
            </button>
          </div>
        </div>
        <p class="card__note">
          Dark is the night desk. Light is the paper sheet. System follows your device appearance; Custom picks your own accent over a dark or light base.
        </p>
      </section>

      <section class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">Active sessions</h2>
          <span class="label">{{ sessionSummary }}</span>
        </header>

        <p v-if="!sessionUser" class="card__note">
          Sign in above to see where your account is signed in.
        </p>

        <template v-else>
          <div v-if="sessionsPending" class="session-list__loading" role="status" aria-live="polite">
            <span class="sr-only">Loading active sessions…</span>
            <span class="token-skeleton shimmer" aria-hidden="true" />
            <span class="token-skeleton token-skeleton--short shimmer" aria-hidden="true" />
          </div>

          <div v-else-if="sessionsError" class="session-list__error" role="alert">
            <p class="form-error">{{ errorMessage(sessionsError, 'Could not load active sessions.') }}</p>
            <button type="button" class="btn btn--sm" @click="refetchSessions()">
              <RefreshCw :size="14" aria-hidden="true" />
              Try again
            </button>
          </div>

          <p v-else-if="!sessions.length" class="session-list__empty">No active sessions found.</p>

          <ul v-else class="session-list">
            <li
              v-for="session in sessions"
              :key="session.id"
              class="session-row"
              :class="{ 'session-row--current': session.current }"
            >
              <span class="session-row__icon" aria-hidden="true">
                <component :is="session.device === 'mobile' ? Smartphone : Monitor" :size="18" />
              </span>
              <div class="session-row__main">
                <div class="session-row__title">
                  <span class="session-row__device">{{ sessionDeviceLabel(session.device) }}</span>
                  <span v-if="session.current" class="session-badge">
                    <span class="dot" aria-hidden="true" />
                    Current session
                  </span>
                </div>
                <div class="session-row__meta">
                  <span class="session-row__meta-item">
                    <template v-if="session.current">Active now</template>
                    <template v-else-if="session.lastSeenAt">Last active {{ formatSessionTime(session.lastSeenAt) }}</template>
                    <template v-else>Active session</template>
                  </span>
                  <span v-if="session.startedAt" class="session-row__meta-item">
                    Started {{ formatSessionTime(session.startedAt) }}
                  </span>
                </div>
              </div>
              <button
                v-if="!session.current"
                type="button"
                class="btn btn--sm btn--ghost btn--danger session-row__signout"
                :disabled="revokingSessionId === session.id || revokingOthers"
                :aria-label="sessionSignOutLabel(session)"
                @click="revokeSession(session)"
              >
                <LogOut :size="14" aria-hidden="true" />
                {{ revokingSessionId === session.id ? 'Signing out…' : 'Sign out' }}
              </button>
            </li>
          </ul>

          <p
            v-if="sessionActionNotice"
            ref="sessionNoticeEl"
            class="card__note session-list__notice"
            role="status"
            tabindex="-1"
          >
            {{ sessionActionNotice }}
          </p>
          <p v-if="sessionActionError" class="form-error" role="alert">{{ sessionActionError }}</p>

          <div v-if="otherSessions.length" class="session-list__actions">
            <button
              type="button"
              class="btn btn--sm btn--ghost btn--danger"
              :disabled="revokingOthers || Boolean(revokingSessionId)"
              :aria-busy="revokingOthers"
              :aria-label="`Sign out ${otherSessions.length} other ${otherSessions.length === 1 ? 'session' : 'sessions'}`"
              @click="revokeOtherSessions"
            >
              <LogOut :size="14" aria-hidden="true" />
              {{ revokingOthers ? 'Signing out…' : 'Sign out other sessions' }}
            </button>
          </div>

          <p class="card__note">
            Each browser you sign in with appears here until you sign out or its session expires.
            Sessions that can no longer authenticate are removed automatically.
            Use Sign out in the Account card to end this session.
          </p>
        </template>
      </section>

      <section class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">Google Drive</h2>
          <span class="label">
            {{ !sessionUser ? 'Sign in first' : google?.connected ? 'Connected' : 'Not connected' }}
          </span>
        </header>

        <p v-if="!sessionUser" class="card__note">
          Sign in above, then connect your Google Drive. Uploads always go to the Drive of the person who uploaded them — the other member's storage is never used as fallback.
        </p>

        <template v-else>
          <div class="rows">
            <div class="row">
              <span class="row__key">Connection</span>
              <span class="row__val row__val--inline">
                <span class="dot" :class="{ 'dot--off': !google?.connected }" />
                <template v-if="google?.connected">Connected</template>
                <template v-else-if="google?.reauthRequired">Reconnect required</template>
                <template v-else>Not connected</template>
              </span>
            </div>
            <div v-if="google?.connected && quota" class="row">
              <span class="row__key">Drive space</span>
              <span class="row__val">
                <template v-if="quota.isUnlimited">Unlimited</template>
                <template v-else>{{ formatBytes(quota.remainingBytes ?? 0) }} free of {{ formatBytes(quota.limit ?? 0) }}</template>
              </span>
            </div>
          </div>

          <p v-if="googleNotice" class="form-note" role="status">{{ googleNotice }}</p>
          <p v-if="googleError" class="form-error" role="alert">{{ googleError }}</p>

          <div class="drive-actions">
            <button
              v-if="!google?.connected"
              type="button"
              class="btn btn--primary"
              :disabled="busy"
              @click="connectGoogle"
            >
              <Link2 :size="15" />
              {{ google?.reauthRequired ? 'Reconnect Google Drive' : 'Connect Google Drive' }}
            </button>
            <button
              v-else
              type="button"
              class="btn btn--danger"
              :disabled="busy"
              @click="disconnectGoogle"
            >
              Disconnect
            </button>
          </div>
          <p class="card__note">Screenshots you upload are stored in your own <em>ScreenshotLibrary</em> folder. Both members see one shared gallery; disconnecting never deletes files from Drive.</p>
        </template>
      </section>

      <section v-if="isStaff" class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">Storage</h2>
          <span class="label">{{ storage?.provider }}</span>
        </header>
        <div v-if="storage">
          <div class="storage__head">
            <span class="storage__used">{{ formatBytes(storage.usedBytes) }}</span>
            <span class="storage__total">of {{ formatBytes(storage.totalBytes) }} · {{ usedPct }}% used</span>
          </div>
          <div class="storage__bar">
            <span class="storage__fill" :style="{ transform: `scaleX(${usedRatio})` }" />
          </div>
          <div class="rows">
            <div class="row">
              <span class="row__key">Status</span>
              <span class="row__val row__val--inline">
                <span class="dot" :class="{ 'dot--off': !storage.connected }" />
                {{ storage.connected ? 'Connected' : 'Disconnected' }}
              </span>
            </div>
          </div>
          <div class="volumes">
            <div v-for="v in storage.volumes" :key="v.name" class="volume">
              <div class="volume__head">
                <span>{{ v.name }}</span>
                <span>{{ formatBytes(v.usedBytes) }} / {{ formatBytes(v.totalBytes) }}</span>
              </div>
              <div class="volume__bar">
                <span class="volume__fill" :style="{ transform: `scaleX(${v.totalBytes > 0 ? Math.min(1, v.usedBytes / v.totalBytes) : 0})` }" />
              </div>
            </div>
          </div>
        </div>
      </section>

      <section class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">API &amp; MCP</h2>
          <span class="label">{{ tokenSummary }}</span>
        </header>

        <div class="rows">
          <div class="row api-endpoint-row">
            <span class="row__key">REST API base URL</span>
            <code class="api-url">{{ apiUrl }}</code>
          </div>
          <div class="row api-endpoint-row">
            <span class="row__key">MCP endpoint URL</span>
            <code class="api-url">{{ mcpUrl }}</code>
          </div>
        </div>

        <p class="card__note">
          API tokens use an <code class="code">Authorization: Bearer &lt;token&gt;</code> header against the archive
          REST API. MCP clients connect to the MCP endpoint URL with the same header.
        </p>
        <p class="card__note">
          MCP tools can search and browse cuts, series, episodes and collections, create collections, add or remove
          cuts from collections, and update cut metadata.
        </p>

        <div class="api-config">
          <div class="api-config__head">
            <span class="label">Client config</span>
            <div class="api-config__actions">
              <button type="button" class="btn btn--sm btn--ghost" aria-label="Copy config" @click="copyMcpConfig">
                <Check v-if="mcpConfigCopied" :size="14" aria-hidden="true" />
                <Copy v-else :size="14" aria-hidden="true" />
                Copy config
              </button>
              <span class="copy-status" role="status" aria-live="polite">{{ mcpConfigCopied ? 'Copied' : '' }}</span>
            </div>
          </div>
          <pre class="api-config__code" tabindex="0"><code>{{ mcpClientConfig }}</code></pre>
          <p v-if="mcpConfigCopyError" class="form-error" role="alert">{{ mcpConfigCopyError }}</p>
        </div>

        <div class="api-section api-tokens">
          <h3 class="api-section__title">API tokens</h3>

          <p v-if="!sessionUser" class="card__note">
            Sign in above to create or revoke API tokens. Each token authenticates scripts and MCP clients against
            the archive.
          </p>

          <template v-else>
            <form class="token-form" @submit.prevent="createToken">
              <label class="token-form__field">
                <span class="label">Token name</span>
                <input
                  id="token-name"
                  v-model="tokenName"
                  class="field"
                  type="text"
                  name="token-name"
                  placeholder="Claude desktop"
                  maxlength="100"
                  autocomplete="off"
                  :disabled="tokenCreating"
                  :aria-describedby="tokenCreateError ? 'token-create-error' : undefined"
                />
              </label>
              <button
                type="submit"
                class="btn btn--primary token-form__submit"
                :disabled="!tokenName.trim() || tokenCreating"
              >
                <KeyRound :size="15" aria-hidden="true" />
                {{ tokenCreating ? 'Creating…' : 'Create token' }}
              </button>
            </form>
            <p v-if="tokenCreateError" id="token-create-error" class="form-error" role="alert">
              {{ tokenCreateError }}
            </p>

            <div v-if="newToken" class="token-once" role="group" aria-label="New API token">
              <div class="token-once__head">
                <p class="token-once__title">
                  <KeyRound :size="14" aria-hidden="true" />
                  New API token — copy it now
                </p>
                <p class="token-once__warning">This token is shown only once. Store it somewhere safe.</p>
                <p class="token-once__meta">
                  Created for <strong>{{ newToken.name }}</strong> · prefix
                  <code class="code">{{ newToken.prefix }}…</code>
                </p>
              </div>
              <code class="token-once__value">{{ newToken.token }}</code>
              <div class="token-once__actions">
                <div class="token-once__copy">
                  <button type="button" class="btn btn--sm btn--primary" aria-label="Copy token" @click="copyNewToken">
                    <Check v-if="newTokenCopied" :size="14" aria-hidden="true" />
                    <Copy v-else :size="14" aria-hidden="true" />
                    Copy token
                  </button>
                  <span class="copy-status" role="status" aria-live="polite">{{ newTokenCopied ? 'Copied' : '' }}</span>
                </div>
                <button type="button" class="btn btn--sm btn--ghost" @click="dismissNewToken">Dismiss</button>
              </div>
              <p v-if="newTokenCopyError" class="form-error" role="alert">{{ newTokenCopyError }}</p>
            </div>

            <div class="token-list">
              <div v-if="tokensPending" class="token-list__loading" role="status" aria-live="polite">
                <span class="sr-only">Loading API tokens…</span>
                <span class="token-skeleton shimmer" aria-hidden="true" />
                <span class="token-skeleton token-skeleton--short shimmer" aria-hidden="true" />
              </div>
              <p v-else-if="tokensError" class="form-error" role="alert">
                {{ errorMessage(tokensError, 'Could not load API tokens.') }}
              </p>
              <p v-else-if="!tokens.length" class="token-list__empty">No API tokens yet.</p>
              <ul v-else class="token-list__items">
                <li v-for="token in tokens" :key="token.id" class="token-row">
                  <div class="token-row__main">
                    <div class="token-row__title">
                      <span class="token-row__name">{{ token.name }}</span>
                      <code class="token-row__prefix">{{ token.prefix }}…</code>
                    </div>
                    <div class="token-row__meta">
                      <span>Created {{ formatTokenCreated(token.createdAt) }}</span>
                      <span aria-hidden="true">·</span>
                      <span>Last used: {{ formatTokenLastUsed(token.lastUsedAt) }}</span>
                    </div>
                  </div>
                  <button
                    type="button"
                    class="btn btn--sm btn--ghost btn--danger token-row__revoke"
                    :disabled="revokingId === token.id"
                    :aria-label="revokingId === token.id ? `Revoking ${token.name}` : `Revoke ${token.name}`"
                    @click="revokeToken(token)"
                  >
                    <Trash2 :size="14" aria-hidden="true" />
                    {{ revokingId === token.id ? 'Revoking…' : 'Revoke' }}
                  </button>
                </li>
              </ul>
              <p v-if="tokenRevokeError" class="form-error" role="alert">{{ tokenRevokeError }}</p>
            </div>
          </template>
        </div>
      </section>

      <section v-if="isStaff" class="panel card card--wide">
        <header class="card__head">
          <h2 class="card__title">Data management</h2>
        </header>

        <div class="rows">
          <div class="row row--stack">
            <span class="row__key">Export</span>
            <span class="row__val">
              Metadata (.json): series, episodes, collections, tags and every cut's details. Full archive (.zip): the same metadata plus every stored image file, for rebuilding the archive under a new account.
            </span>
          </div>
        </div>
        <div class="drive-actions">
          <button
            class="btn btn--primary export-btn"
            :class="{ 'is-done': exportDoneMode === 'json' }"
            type="button"
            :disabled="exporting"
            @click="exportArchive"
          >
            <svg v-if="exportDoneMode === 'json'" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path class="export-check-path" d="M5 13l4 4L19 7" />
            </svg>
            <Download v-else :size="15" />
            {{ exportDoneMode === 'json' ? 'Metadata exported' : exporting && activeExportMode === 'json' ? activeExportLabel : 'Export metadata (.json)' }}
          </button>
          <button
            class="btn export-btn"
            :class="{ 'is-done': exportDoneMode === 'zip' }"
            type="button"
            :disabled="exporting"
            @click="exportFullArchive"
          >
            <svg v-if="exportDoneMode === 'zip'" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path class="export-check-path" d="M5 13l4 4L19 7" />
            </svg>
            <Download v-else :size="15" />
            {{ exportDoneMode === 'zip' ? 'Archive ready' : exporting && activeExportMode === 'zip' ? activeExportLabel : 'Export full archive (.zip)' }}
          </button>
        </div>
        <div
          class="export-drawer"
          :class="{ 'is-open': exportDrawerOpen }"
          :inert="!exportDrawerOpen"
          :aria-hidden="!exportDrawerOpen"
        >
          <div class="export-drawer__inner">
            <div class="export-pack" aria-hidden="true">
              <span class="export-pack__card export-pack__card--1" style="--tx: -18px; --rot: -14deg" />
              <span class="export-pack__card export-pack__card--2" style="--tx: 14px; --rot: 10deg" />
              <span class="export-pack__card export-pack__card--3" style="--tx: -4px; --rot: -6deg" />
              <svg class="export-pack__box" width="38" height="24" viewBox="0 0 38 24" fill="none" aria-hidden="true">
                <path d="M2 8L6 2H32L36 8V22H2V8Z" class="export-pack__box-body" stroke-width="1.5" />
                <path d="M2 8H36" class="export-pack__box-line" stroke-width="1.5" />
                <rect x="13" y="13" width="12" height="3" rx="1.5" class="export-pack__box-tab" />
              </svg>
            </div>
            <div class="export-progress">
              <div
                class="export-progress__track"
                :class="{ 'is-indeterminate': exportPct === null, 'is-done': exportDoneMode !== null }"
                role="progressbar"
                aria-valuemin="0"
                aria-valuemax="100"
                :aria-valuenow="exportPct ?? undefined"
                :aria-label="exportStageText"
              >
                <div
                  class="export-progress__fill"
                  :style="exportPct !== null ? { transform: `scaleX(${exportPct / 100})` } : undefined"
                />
              </div>
              <div class="export-progress__meta">
                <span class="export-progress__texts">
                  <span aria-live="polite">{{ exportStageText }}</span>
                  <span v-if="exportSubText" class="export-progress__sub">{{ exportSubText }}</span>
                </span>
                <span class="export-progress__pct">{{ exportPct !== null ? `${exportPct}%` : '…' }}</span>
              </div>
            </div>
          </div>
        </div>
        <p class="card__note">
          The .zip contains every private image — treat it like a backup. Single cuts are deleted from the viewer; a collection is deleted from its own page.
        </p>

        <div class="rows">
          <div class="row row--stack">
            <span class="row__key">Import</span>
            <span class="row__val">
              Restore from a metadata (.json) or full-archive (.zip) AnimeArchive export. A .zip also restores image files into your connected Drive (or local disk).
            </span>
          </div>
        </div>
        <div class="drive-actions">
          <input
            ref="importInput"
            type="file"
            accept="application/json,.json,application/zip,.zip"
            class="sr-only"
            @change="onImportFile"
          />
          <button class="btn btn--primary" type="button" :disabled="importing" @click="openImportPicker">
            <Upload :size="15" />
            {{ importing ? 'Importing…' : 'Import archive' }}
          </button>
        </div>
        <p class="card__note">
          Existing series, episodes, tags and collections are kept and matched by name. JSON imports stay metadata-only; .zip imports bring the images back too, and re-importing the same bundle changes nothing.
        </p>

        <p v-if="dataNotice" class="form-note" role="status">{{ dataNotice }}</p>
        <p v-if="dataError" class="form-error" role="alert">{{ dataError }}</p>

        <ConfirmationDialog
          :open="exportConfirmOpen"
          title="Download full archive?"
          :description="exportConfirmDescription"
          confirm-label="Download .zip"
          confirm-tone="primary"
          @confirm="confirmFullExport"
          @cancel="cancelFullExport"
        />

        <div v-if="isStaff" class="danger-zone">
          <h3 class="danger-zone__title">Danger zone</h3>
          <p class="card__note">
            Deleting every cut removes each frame from the archive — and any Drive files behind them.
            This cannot be undone. Type <code class="code">DELETE ALL CUTS</code> to confirm.
          </p>
          <div class="danger-zone__row">
            <input
              v-model="wipeConfirm"
              class="field"
              placeholder="DELETE ALL CUTS"
              aria-label="Type DELETE ALL CUTS to confirm deleting every cut"
              autocomplete="off"
            />
            <button
              class="btn btn--danger"
              type="button"
              :disabled="!wipeArmed || wiping"
              @click="wipeArchive"
            >
              <Trash2 :size="15" />
              {{ wiping ? 'Deleting…' : 'Delete all cuts' }}
            </button>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { Camera, Check, Copy, Download, KeyRound, Link2, LogIn, LogOut, Monitor, Moon, Palette, RefreshCw, Smartphone, Sun, Trash2, Upload } from '@lucide/vue'
import { api } from '~/services/api/client'
import { apiBase, errorMessage } from '~/services/api/http'
import type {
  ApiToken,
  ApiTokenCreated,
  BundleExportProgress,
  ImportResult,
  MemberProfile,
  SessionRevokeResult,
  UserSession,
} from '~/services/api/types'
import {
  invalidateGoogleData,
  queryKeys,
  useApiTokensQuery,
  useAppSessionsQuery,
  useGoogleQuotaQuery,
  useGoogleStatusQuery,
  useMembersQuery,
  useSessionQuery,
  useStorageQuery,
} from '~/services/api/queries'
import { AVATAR_MAX_BYTES, isAvatarType } from '~/utils/avatar'
import { formatBytes, shortDate } from '~/utils/catalog'

const { mode, custom, setMode, setCustomAccent, setCustomBase } = useTheme()

const themeOptions = [
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'system', label: 'System', icon: Monitor },
  { value: 'custom', label: 'Custom', icon: Palette },
] as const

const onCustomAccentInput = (event: Event) => {
  setCustomAccent((event.target as HTMLInputElement).value)
}

// Native radio-group keyboard pattern: one tab stop (the checked option),
// arrows move focus + selection, Home/End jump to the ends. Space/Enter
// still activate the focused button natively.
const themeModeButtons = ref<(HTMLElement | null)[]>([])
const setThemeModeButtonRef = (el: unknown, index: number) => {
  themeModeButtons.value[index] = el instanceof HTMLElement ? el : null
}
const onThemeModeKeydown = (event: KeyboardEvent, index: number) => {
  const count = themeOptions.length
  let nextIndex: number | null = null
  switch (event.key) {
    case 'ArrowRight':
    case 'ArrowDown':
      nextIndex = (index + 1) % count
      break
    case 'ArrowLeft':
    case 'ArrowUp':
      nextIndex = (index - 1 + count) % count
      break
    case 'Home':
      nextIndex = 0
      break
    case 'End':
      nextIndex = count - 1
      break
    default:
      return
  }
  event.preventDefault()
  setMode(themeOptions[nextIndex]!.value)
  themeModeButtons.value[nextIndex]?.focus()
}
const queryClient = useQueryClient()
const { data: sessionData } = useSessionQuery()
const sessionUser = computed(() => sessionData.value ?? null)
const isStaff = computed(() => Boolean(sessionUser.value?.isStaff))
const { data: storageData } = useStorageQuery(isStaff)
const storage = computed(() => storageData.value ?? null)
const usedRatio = computed(() => {
  if (!storage.value || storage.value.totalBytes <= 0) return 0
  return Math.min(1, storage.value.usedBytes / storage.value.totalBytes)
})
const usedPct = computed(() => Math.round(usedRatio.value * 100))

const username = ref('')
const password = ref('')
const authError = ref('')

const { data: membersData } = useMembersQuery()
const members = computed<MemberProfile[]>(() => membersData.value ?? [])
const currentMember = computed(
  () => members.value.find((member) => member.username === sessionUser.value?.username) ?? null,
)
const profileDisplayName = computed(
  () => currentMember.value?.name || sessionUser.value?.username || '',
)
const profileAvatarUrl = computed(() => currentMember.value?.avatarUrl || '')
const avatarLoadFailedUrl = ref('')
const profileAvatar = computed(() =>
  profileAvatarUrl.value && avatarLoadFailedUrl.value !== profileAvatarUrl.value
    ? profileAvatarUrl.value
    : '',
)
const markProfileAvatarFailed = () => {
  avatarLoadFailedUrl.value = profileAvatarUrl.value
}
const profileInitial = computed(() => {
  const name = (profileDisplayName.value || '?').trim()
  return (name.charAt(0) || '?').toUpperCase()
})
const avatarInput = ref<HTMLInputElement | null>(null)
const avatarSaving = ref(false)
const avatarNotice = ref('')
const avatarError = ref('')
const profilePhotoDescribedBy = computed(() =>
  avatarError.value ? 'profile-photo-hint profile-photo-error' : 'profile-photo-hint',
)

const sessionsEnabled = computed(() => Boolean(sessionUser.value))
const {
  data: sessionsData,
  isPending: sessionsPending,
  error: sessionsError,
  refetch: refetchSessions,
} = useAppSessionsQuery(sessionsEnabled)
const sessions = computed<UserSession[]>(() => sessionsData.value ?? [])
const sessionSummary = computed(() => {
  if (!sessionUser.value) return 'Sign in first'
  if (sessionsPending.value) return 'Loading…'
  if (sessionsError.value) return 'Unavailable'
  const count = sessions.value.length
  if (!count) return 'None'
  return `${count} ${count === 1 ? 'session' : 'sessions'}`
})
const sessionDeviceLabel = (device: UserSession['device']) =>
  device === 'mobile' ? 'Phone / mobile' : 'Desktop'
const formatSessionTime = (iso: string) => {
  const date = new Date(iso)
  return Number.isNaN(date.getTime())
    ? 'Unknown'
    : date.toLocaleString(undefined, {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
}

const otherSessions = computed(() => sessions.value.filter((session) => !session.current))
const revokingSessionId = ref<string | null>(null)
const revokingOthers = ref(false)
const sessionActionNotice = ref('')
const sessionActionError = ref('')
const sessionNoticeEl = ref<HTMLElement | null>(null)
const sessionSignOutLabel = (session: UserSession) => {
  const label = `Sign out ${sessionDeviceLabel(session.device)} session`
  // Two phones look identical to a screen reader without the activity time.
  const seen = session.lastSeenAt
    ? `last active ${formatSessionTime(session.lastSeenAt)}`
    : session.startedAt
      ? `started ${formatSessionTime(session.startedAt)}`
      : ''
  return seen ? `${label}, ${seen}` : label
}
const applySessionResult = (result: SessionRevokeResult) => {
  queryClient.setQueryData(queryKeys.appSessions, result.sessions)
}
// The revoked row's button unmounts with the list update, so land focus on the
// status notice instead of dropping the keyboard user on the document body.
const announceSessionAction = async (message: string) => {
  sessionActionNotice.value = message
  await nextTick()
  sessionNoticeEl.value?.focus()
}
const revokeOtherSessions = async () => {
  if (revokingOthers.value || revokingSessionId.value) return
  sessionActionError.value = ''
  sessionActionNotice.value = ''
  revokingOthers.value = true
  try {
    const result = await api.revokeOtherSessions()
    applySessionResult(result)
    const count = result.revoked
    await announceSessionAction(
      count
        ? `Signed out ${count} other ${count === 1 ? 'session' : 'sessions'}.`
        : 'No other sessions to sign out.',
    )
  } catch (error) {
    sessionActionError.value = errorMessage(error, 'Could not sign out the other sessions.')
  } finally {
    revokingOthers.value = false
  }
}
const revokeSession = async (session: UserSession) => {
  if (session.current || revokingSessionId.value || revokingOthers.value) return
  sessionActionError.value = ''
  sessionActionNotice.value = ''
  revokingSessionId.value = session.id
  try {
    const result = await api.revokeAppSession(session.id)
    applySessionResult(result)
    await announceSessionAction(`${sessionDeviceLabel(session.device)} session signed out.`)
  } catch (error) {
    sessionActionError.value = errorMessage(error, 'Could not sign out that session.')
    // A 404 means the row was already gone: refresh so the stale entry leaves.
    void refetchSessions()
  } finally {
    revokingSessionId.value = null
  }
}

const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const passwordSaving = ref(false)
const passwordNotice = ref('')
const passwordError = ref('')
const passwordFieldErrors = ref({ currentPassword: false, newPassword: false, confirmPassword: false })
const passwordFilled = computed(() =>
  Boolean(currentPassword.value && newPassword.value && confirmPassword.value),
)

const googleEnabled = computed(() => Boolean(sessionUser.value))
const { data: googleData } = useGoogleStatusQuery(googleEnabled)
const google = computed(() => googleData.value ?? null)
const quotaEnabled = computed(() => Boolean(sessionUser.value && google.value?.connected))
const { data: quotaData } = useGoogleQuotaQuery(quotaEnabled)
const quota = computed(() => quotaData.value ?? null)

const apiUrl = computed(() => apiBase())
const mcpUrl = computed(() => `${apiUrl.value}/mcp/`)
const mcpClientConfig = computed(() =>
  [
    '{',
    '  "mcpServers": {',
    '    "animearchive": {',
    `      "url": ${JSON.stringify(mcpUrl.value)},`,
    '      "headers": { "Authorization": "Bearer <your-api-token>" }',
    '    }',
    '  }',
    '}',
  ].join('\n'),
)
const mcpConfigCopied = ref(false)
const mcpConfigCopyError = ref('')
let mcpConfigCopiedTimer: ReturnType<typeof setTimeout> | null = null

const tokensEnabled = computed(() => Boolean(sessionUser.value))
const {
  data: tokensData,
  isPending: tokensPending,
  error: tokensError,
} = useApiTokensQuery(tokensEnabled)
const tokens = computed<ApiToken[]>(() => tokensData.value ?? [])
const tokenSummary = computed(() => {
  if (!sessionUser.value) return 'Sign in first'
  if (tokensPending.value) return 'Loading…'
  if (tokensError.value) return 'Unavailable'
  const count = tokens.value.length
  return `${count} ${count === 1 ? 'token' : 'tokens'}`
})
const tokenName = ref('')
const tokenCreating = ref(false)
const tokenCreateError = ref('')
const newToken = ref<ApiTokenCreated | null>(null)
const newTokenCopied = ref(false)
const newTokenCopyError = ref('')
let newTokenCopiedTimer: ReturnType<typeof setTimeout> | null = null
const revokingId = ref<string | null>(null)
const tokenRevokeError = ref('')

const googleError = ref('')
const googleNotice = ref('')
const busy = ref(false)

const exporting = ref(false)
const importing = ref(false)
const importInput = ref<HTMLInputElement | null>(null)
const wiping = ref(false)
const wipeConfirm = ref('')
const dataNotice = ref('')
const dataError = ref('')
const WIPE_PHRASE = 'DELETE ALL CUTS'
const wipeArmed = computed(() => wipeConfirm.value.trim() === WIPE_PHRASE)

const exportDrawerOpen = ref(false)
const exportPct = ref<number | null>(null)
const exportStageText = ref('')
const exportDoneMode = ref<'json' | 'zip' | null>(null)
const activeExportMode = ref<'json' | 'zip' | null>(null)
const exportSubText = computed(() =>
  activeExportMode.value === 'json'
    ? 'Series, episodes, collections & tags'
    : activeExportMode.value === 'zip'
      ? 'Series, episodes, cuts & private covers'
      : '',
)
const activeExportLabel = computed(() =>
  exportPct.value !== null
    ? `${exportStageText.value} ${exportPct.value}%`
    : exportStageText.value,
)
let exportTimer: ReturnType<typeof setTimeout> | null = null
const clearExportTimer = () => {
  if (exportTimer) clearTimeout(exportTimer)
  exportTimer = null
}
const beginExport = (mode: 'json' | 'zip') => {
  clearExportTimer()
  exportDoneMode.value = null
  activeExportMode.value = mode
  // Indeterminate until the first real progress event lands: a frozen 0%
  // reads as "nothing is happening" during the metadata phase.
  exportPct.value = null
  exportStageText.value =
    mode === 'zip' ? 'Indexing metadata…' : 'Gathering series metadata…'
  exportDrawerOpen.value = true
}
const finishExport = (mode: 'json' | 'zip') => {
  exportPct.value = 100
  exportStageText.value = mode === 'json' ? 'Metadata exported' : 'Archive ready'
  exportDoneMode.value = mode
  clearExportTimer()
  exportTimer = setTimeout(() => {
    exportDrawerOpen.value = false
    exportDoneMode.value = null
    activeExportMode.value = null
    exportTimer = null
  }, 2200)
}
const failExport = () => {
  clearExportTimer()
  exportDrawerOpen.value = false
  exportDoneMode.value = null
  activeExportMode.value = null
}
const onBundleProgress = (event: BundleExportProgress) => {
  if (event.stage === 'metadata') {
    exportStageText.value = 'Gathering series metadata…'
    const total = event.total || 0
    exportPct.value = total ? Math.round((((event.done || 0) / total) * 15)) : null
  } else if (event.stage === 'bundling') {
    exportStageText.value = 'Bundling cover images…'
    const total = event.total || 0
    exportPct.value = total
      ? 15 + Math.min(70, Math.round(((event.done || 0) / total) * 70))
      : 85
  } else if (event.stage === 'finalizing') {
    exportStageText.value = 'Writing manifest…'
    exportPct.value = Math.max(exportPct.value ?? 0, 85)
  } else if (event.stage === 'downloading') {
    exportStageText.value = 'Downloading archive…'
    if (event.totalBytes) exportPct.value = 85 + Math.round(((event.loaded || 0) / event.totalBytes) * 15)
  }
}

const exportArchive = async () => {
  dataNotice.value = ''
  dataError.value = ''
  exporting.value = true
  beginExport('json')
  try {
    await api.exportArchive('json', (loaded, total) => {
      exportPct.value = total ? Math.round((loaded / total) * 100) : null
    })
    dataNotice.value = 'Export downloaded.'
    finishExport('json')
  } catch (error) {
    dataError.value = errorMessage(error, 'Could not export the archive.')
    failExport()
  } finally {
    exporting.value = false
  }
}

const exportConfirmOpen = ref(false)
const exportSummaryLine = ref('')
const exportSummaryLoading = ref(false)

const exportConfirmDescription = computed(() => {
  const warning =
    'This ZIP contains every private image in the archive. Treat it like a backup — anyone with the file can see every cut.'
  return exportSummaryLine.value
    ? `${warning} ${exportSummaryLine.value}`
    : warning
})

const exportFullArchive = async () => {
  if (exportSummaryLoading.value || exporting.value) return
  dataNotice.value = ''
  dataError.value = ''
  exportSummaryLine.value = ''
  exportSummaryLoading.value = true
  try {
    const summary = await api.exportBundleSummary()
    exportSummaryLine.value = `${summary.images} cuts, about ${formatBytes(summary.totalBytes)} of stored images.`
  } catch {
    /* the generic warning still applies */
  } finally {
    exportSummaryLoading.value = false
  }
  // `exporting` is only set once the member confirms, so the trigger stays
  // enabled while the dialog is open and the modal can restore focus to it.
  exportConfirmOpen.value = true
}

const cancelFullExport = () => {
  exportConfirmOpen.value = false
}

const confirmFullExport = async () => {
  exportConfirmOpen.value = false
  exporting.value = true
  beginExport('zip')
  try {
    await api.exportBundleWithProgress(onBundleProgress)
    dataNotice.value = 'Full archive bundle downloaded.'
    finishExport('zip')
  } catch (error) {
    dataError.value = errorMessage(error, 'Could not export the full archive.')
    failExport()
  } finally {
    exporting.value = false
  }
}

const importSummary = (result: ImportResult): string => {
  const sections = [
    { label: 'series', ...result.anime },
    { label: 'episodes', ...result.episodes },
    { label: 'collections', ...result.collections },
    { label: 'tags', ...result.tags },
    { label: 'cuts', ...result.images },
  ]
  const counts = sections.map((section) => `${section.created + section.updated} ${section.label}`)
  const updated = sections.reduce((total, section) => total + section.updated, 0)
  let summary = `Imported ${counts.join(', ')}.`
  if (result.files) {
    const { stored, existing, failed, coversStored } = result.files
    summary += ` Images: ${stored} restored, ${existing} already present, ${failed} failed.`
    if (coversStored > 0) summary += ` ${coversStored} covers restored.`
  }
  return updated > 0
    ? `${summary} ${updated} existing ${updated === 1 ? 'record was' : 'records were'} updated.`
    : summary
}

const importArchive = async (file: File) => {
  dataNotice.value = ''
  dataError.value = ''
  importing.value = true
  try {
    const result = await api.importArchive(file)
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
      queryClient.invalidateQueries({ queryKey: queryKeys.anime }),
      queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
      queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
    ])
    dataNotice.value = importSummary(result)
    if (result.warnings.length) {
      const first = result.warnings[0]
      dataError.value = `${result.warnings.length} ${result.warnings.length === 1 ? 'warning' : 'warnings'}: ${first}`
    }
  } catch (error) {
    dataError.value = errorMessage(error, 'Could not import the archive.')
  } finally {
    importing.value = false
  }
}

const openImportPicker = () => {
  if (importing.value) return
  importInput.value?.click()
}

const onImportFile = async (event: Event) => {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0] ?? null
  if (input) input.value = ''
  if (!file || importing.value) return
  await importArchive(file)
}

const wipeArchive = async () => {
  if (!isStaff.value || !wipeArmed.value || wiping.value) return
  dataNotice.value = ''
  dataError.value = ''
  wiping.value = true
  try {
    const result = await api.wipeArchive(wipeConfirm.value.trim())
    wipeConfirm.value = ''
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.screenshots }),
      queryClient.invalidateQueries({ queryKey: queryKeys.collections }),
      queryClient.invalidateQueries({ queryKey: queryKeys.storage }),
    ])
    dataNotice.value = `Deleted ${result.deleted} ${result.deleted === 1 ? 'cut' : 'cuts'}.`
    if (result.failed.length) {
      const first = result.failed[0]
      dataError.value = `${result.failed.length} ${result.failed.length === 1 ? 'cut' : 'cuts'} could not be deleted: ${first?.message ?? 'unknown error'}`
    }
  } catch (error) {
    dataError.value = errorMessage(error, 'Could not delete the archive.')
  } finally {
    wiping.value = false
  }
}

const writeClipboard = async (text: string) => {
  const clipboard = typeof navigator === 'undefined' ? undefined : navigator.clipboard
  if (!clipboard || typeof clipboard.writeText !== 'function') {
    throw new Error('Clipboard access is unavailable.')
  }
  await clipboard.writeText(text)
}

const copyMcpConfig = async () => {
  mcpConfigCopyError.value = ''
  try {
    await writeClipboard(mcpClientConfig.value)
    mcpConfigCopied.value = true
    if (mcpConfigCopiedTimer) clearTimeout(mcpConfigCopiedTimer)
    mcpConfigCopiedTimer = setTimeout(() => {
      mcpConfigCopied.value = false
      mcpConfigCopiedTimer = null
    }, 2000)
  } catch {
    mcpConfigCopied.value = false
    mcpConfigCopyError.value = 'Could not copy the config. Select the snippet and copy it manually.'
  }
}

const resetNewTokenCopyState = () => {
  if (newTokenCopiedTimer) {
    clearTimeout(newTokenCopiedTimer)
    newTokenCopiedTimer = null
  }
  newTokenCopied.value = false
  newTokenCopyError.value = ''
}

const dismissNewToken = () => {
  newToken.value = null
  resetNewTokenCopyState()
}

const copyNewToken = async () => {
  if (!newToken.value) return
  newTokenCopyError.value = ''
  try {
    await writeClipboard(newToken.value.token)
    newTokenCopied.value = true
    if (newTokenCopiedTimer) clearTimeout(newTokenCopiedTimer)
    newTokenCopiedTimer = setTimeout(() => {
      newTokenCopied.value = false
      newTokenCopiedTimer = null
    }, 2000)
  } catch {
    newTokenCopied.value = false
    newTokenCopyError.value = 'Could not copy the token. Select it and copy it manually.'
  }
}

const createToken = async () => {
  const name = tokenName.value.trim()
  if (!name || tokenCreating.value) return
  tokenCreateError.value = ''
  tokenRevokeError.value = ''
  tokenCreating.value = true
  try {
    const created = await api.createApiToken(name)
    resetNewTokenCopyState()
    newToken.value = created
    tokenName.value = ''
    await queryClient.invalidateQueries({ queryKey: queryKeys.apiTokens })
  } catch (error) {
    tokenCreateError.value = errorMessage(error, 'Could not create the API token.')
  } finally {
    tokenCreating.value = false
  }
}

const revokeToken = async (token: ApiToken) => {
  if (revokingId.value) return
  tokenRevokeError.value = ''
  revokingId.value = token.id
  try {
    await api.revokeApiToken(token.id)
    if (newToken.value?.id === token.id) dismissNewToken()
    await queryClient.invalidateQueries({ queryKey: queryKeys.apiTokens })
  } catch (error) {
    tokenRevokeError.value = errorMessage(error, 'Could not revoke the API token.')
  } finally {
    revokingId.value = null
  }
}

const formatTokenCreated = (iso: string) => {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? 'Unknown' : shortDate(iso)
}

const formatTokenLastUsed = (iso?: string | null) => {
  if (!iso) return 'Never'
  return formatTokenCreated(iso)
}

onBeforeUnmount(() => {
  if (mcpConfigCopiedTimer) clearTimeout(mcpConfigCopiedTimer)
  if (newTokenCopiedTimer) clearTimeout(newTokenCopiedTimer)
  clearExportTimer()
})

const route = useRoute()
const outcome = route.query.google
if (outcome === 'connected') {
  googleNotice.value = 'Google Drive connected.'
} else if (outcome === 'error') {
  googleError.value =
    typeof route.query.message === 'string' && route.query.message
      ? route.query.message
      : 'Could not connect Google Drive.'
}

const signIn = async () => {
  authError.value = ''
  busy.value = true
  try {
    const user = await api.appLogin(username.value.trim(), password.value)
    password.value = ''
    dismissNewToken()
    tokenName.value = ''
    tokenCreateError.value = ''
    tokenRevokeError.value = ''
    queryClient.removeQueries({ queryKey: queryKeys.apiTokens })
    queryClient.removeQueries({ queryKey: queryKeys.appSessions })
    queryClient.setQueryData(queryKeys.session, user)
    queryClient.removeQueries({ queryKey: queryKeys.google })
    await queryClient.invalidateQueries({ queryKey: queryKeys.google })
  } catch (error) {
    authError.value = errorMessage(error, 'Sign-in failed.')
  } finally {
    busy.value = false
  }
}

const openAvatarPicker = () => {
  if (!avatarSaving.value) avatarInput.value?.click()
}

const onAvatarPick = async (event: Event) => {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0] ?? null
  if (input) input.value = ''
  if (!file || avatarSaving.value || !sessionUser.value) return
  avatarNotice.value = ''
  avatarError.value = ''
  if (!isAvatarType(file.type)) {
    avatarError.value = 'Choose a JPG, PNG, WebP or GIF image.'
    return
  }
  if (file.size > AVATAR_MAX_BYTES) {
    avatarError.value = 'Choose an image smaller than 5 MB.'
    return
  }
  avatarSaving.value = true
  try {
    const updated = await api.uploadProfileAvatar(file)
    queryClient.setQueryData<MemberProfile[]>(queryKeys.members, (current) =>
      current?.map((member) => (member.id === updated.id ? updated : member)),
    )
    avatarLoadFailedUrl.value = ''
    avatarNotice.value = 'Profile photo updated.'
    await queryClient.invalidateQueries({ queryKey: queryKeys.members })
  } catch (error) {
    avatarError.value = errorMessage(error, 'Could not upload the profile photo.')
  } finally {
    avatarSaving.value = false
  }
}

const removeAvatar = async () => {
  if (avatarSaving.value || !sessionUser.value) return
  avatarNotice.value = ''
  avatarError.value = ''
  avatarSaving.value = true
  try {
    const updated = await api.removeProfileAvatar()
    queryClient.setQueryData<MemberProfile[]>(queryKeys.members, (current) =>
      current?.map((member) => (member.id === updated.id ? updated : member)),
    )
    avatarLoadFailedUrl.value = ''
    avatarNotice.value = 'Profile photo removed.'
    await queryClient.invalidateQueries({ queryKey: queryKeys.members })
  } catch (error) {
    avatarError.value = errorMessage(error, 'Could not remove the profile photo.')
  } finally {
    avatarSaving.value = false
  }
}

const clearPasswordError = () => {
  passwordError.value = ''
  passwordFieldErrors.value = { currentPassword: false, newPassword: false, confirmPassword: false }
}

const firstMessage = (value: unknown): string => {
  if (Array.isArray(value)) return value.filter((entry) => typeof entry === 'string').join(' ')
  return typeof value === 'string' ? value : ''
}

const signOut = async () => {
  await api.appLogout().catch(() => {})
  queryClient.setQueryData(queryKeys.session, null)
  queryClient.removeQueries({ queryKey: queryKeys.google })
  queryClient.removeQueries({ queryKey: queryKeys.apiTokens })
  queryClient.removeQueries({ queryKey: queryKeys.appSessions })
  dismissNewToken()
  tokenName.value = ''
  tokenCreateError.value = ''
  tokenRevokeError.value = ''
  googleError.value = ''
  avatarNotice.value = ''
  avatarError.value = ''
  currentPassword.value = ''
  newPassword.value = ''
  confirmPassword.value = ''
  passwordNotice.value = ''
  clearPasswordError()
}

const changePassword = async () => {
  if (passwordSaving.value || !passwordFilled.value) return
  passwordNotice.value = ''
  clearPasswordError()
  if (newPassword.value !== confirmPassword.value) {
    passwordError.value = 'New passwords do not match.'
    passwordFieldErrors.value.confirmPassword = true
    return
  }
  passwordSaving.value = true
  try {
    await api.appChangePassword(currentPassword.value, newPassword.value, confirmPassword.value)
    currentPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    passwordNotice.value = 'Password updated.'
  } catch (error) {
    const data = (error as { data?: unknown } | null)?.data as
      | { message?: unknown; errors?: Record<string, unknown> }
      | undefined
    const errors: Record<string, unknown> =
      data?.errors && typeof data.errors === 'object' ? data.errors : {}
    passwordFieldErrors.value = {
      currentPassword: Boolean(firstMessage(errors.currentPassword).trim()),
      newPassword: Boolean(firstMessage(errors.newPassword).trim()),
      confirmPassword: Boolean(firstMessage(errors.confirmPassword).trim()),
    }
    const apiMessage = typeof data?.message === 'string' && data.message.trim() ? data.message : ''
    const fieldMessage = [
      firstMessage(errors.nonFieldErrors),
      firstMessage(errors.currentPassword),
      firstMessage(errors.newPassword),
      firstMessage(errors.confirmPassword),
    ].find((message) => message.trim())
    passwordError.value = apiMessage || fieldMessage || errorMessage(error, 'Could not change the password.')
  } finally {
    passwordSaving.value = false
  }
}

const connectGoogle = async () => {
  googleError.value = ''
  busy.value = true
  try {
    const url = await api.googleLoginUrl()
    window.location.href = url
  } catch (error) {
    googleError.value = errorMessage(error, 'Could not start Google sign-in.')
    busy.value = false
  }
}

const disconnectGoogle = async () => {
  googleError.value = ''
  busy.value = true
  try {
    await api.googleDisconnect()
    await invalidateGoogleData(queryClient)
  } catch (error) {
    googleError.value = errorMessage(error, 'Could not disconnect Google Drive.')
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.settings__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}
.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
}
.card--wide {
  grid-column: 1 / -1;
}
.card__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line);
}
.card__title {
  font-family: var(--font-display);
  font-size: 20px;
  line-height: 26px;
  font-weight: 600;
}
.card__note {
  font-size: 12px;
  line-height: 18px;
  color: var(--text-muted);
}
.rows {
  display: flex;
  flex-direction: column;
}
.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 7px 0;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
}
.row:last-child {
  border-bottom: none;
}
.row__key {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}
.row__val {
  min-width: 0;
  color: var(--text);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.row__val--inline {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 10px;
}
/* Prose rows: the value is a sentence, so it sits on its own line under the
   key instead of being squeezed into a right-hand column. */
.row--stack {
  flex-wrap: wrap;
  gap: 2px 12px;
}
.row--stack .row__val {
  flex: 1 1 100%;
}
.storage__head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
  margin-bottom: 8px;
}
.storage__used {
  font-family: var(--font-mono);
  font-size: 24px;
  line-height: 28px;
  font-variant-numeric: tabular-nums;
}
.storage__total {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.storage__bar {
  height: 6px;
  border-radius: var(--r-pill);
  background: var(--raised);
  overflow: hidden;
  margin-bottom: 16px;
}
.storage__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--positive);
}
.dot--off {
  background: var(--danger);
}
.volumes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 16px;
  padding-top: 4px;
}
.volume__head {
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 2px 8px;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--text-muted);
  margin-bottom: 5px;
  font-variant-numeric: tabular-nums;
}
.volume__bar {
  height: 4px;
  border-radius: var(--r-pill);
  background: var(--raised);
  overflow: hidden;
}
.volume__fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--text-2);
  transform-origin: left;
  transition: transform var(--dur-4) var(--ease);
}
.signin {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.signin__members {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.signin__field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.signin__field .field {
  width: 100%;
}
.signin__submit {
  align-self: flex-start;
}
.password-form__field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.password-form__submit {
  align-self: flex-start;
}
.form-error {
  font-size: 12px;
  line-height: 17px;
  color: var(--danger);
}
.form-note {
  font-size: 12px;
  line-height: 17px;
  color: var(--positive);
}
.drive-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}
.export-drawer {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.45s var(--ease);
}
.export-drawer.is-open {
  grid-template-rows: 1fr;
}
.export-drawer__inner {
  min-height: 0;
  overflow: hidden;
  display: flex;
  align-items: center;
  gap: 18px;
  margin-top: 12px;
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--surface);
  opacity: 0;
  transition: opacity 0.3s var(--ease);
}
.export-drawer.is-open .export-drawer__inner {
  opacity: 1;
}
.export-btn {
  min-width: 228px;
}
.export-btn.is-done {
  background: #2fa876;
  border-color: #2fa876;
  color: #07130d;
}
.export-btn.is-done:hover {
  background: #2fa876;
  border-color: #2fa876;
}
@keyframes export-check-draw {
  from {
    stroke-dashoffset: 24;
  }
  to {
    stroke-dashoffset: 0;
  }
}
.export-check-path {
  stroke-dasharray: 24;
  stroke-dashoffset: 24;
  animation: export-check-draw 0.34s ease-out forwards;
}
.export-pack {
  position: relative;
  flex-shrink: 0;
  width: 64px;
  height: 48px;
  overflow: hidden;
}
.export-pack__box {
  position: absolute;
  z-index: 2;
  left: 50%;
  bottom: 0;
  transform: translateX(-50%);
}
.export-pack__box-body {
  fill: var(--elevated);
  stroke: var(--accent-fill);
}
.export-pack__box-line {
  stroke: var(--accent-fill);
}
.export-pack__box-tab {
  fill: var(--accent);
}
.export-pack__card {
  position: absolute;
  bottom: 16px;
  left: 50%;
  width: 24px;
  height: 18px;
  margin-left: -12px;
  border: 1px solid rgba(255, 255, 255, 0.4);
  border-radius: 3px;
}
.export-drawer.is-open .export-pack__card {
  animation-name: export-pack-drop;
  animation-duration: 1.15s;
  animation-timing-function: cubic-bezier(0.22, 1, 0.36, 1);
  animation-iteration-count: infinite;
}
.export-drawer.is-open .export-pack__card--2 {
  animation-delay: 0.35s;
}
.export-drawer.is-open .export-pack__card--3 {
  animation-delay: 0.7s;
}
.export-pack__card--1 {
  background: var(--accent-fill);
}
.export-pack__card--2 {
  background: var(--accent);
}
.export-pack__card--3 {
  background: var(--accent-fill-hover);
}
@keyframes export-pack-drop {
  0% {
    transform: translate(var(--tx, -28px), -24px) rotate(var(--rot, -10deg)) scale(0.95);
    opacity: 0;
  }
  28% {
    opacity: 1;
  }
  72% {
    transform: translate(0, 0) rotate(0deg) scale(0.7);
    opacity: 1;
  }
  100% {
    transform: translate(0, 14px) rotate(0deg) scale(0.35);
    opacity: 0;
  }
}
.export-progress {
  flex: 1;
  min-width: 0;
}
.export-progress__track {
  height: 6px;
  border-radius: var(--r-pill);
  background: var(--elevated);
  overflow: hidden;
}
.export-progress__fill {
  width: 100%;
  height: 100%;
  border-radius: inherit;
  background: var(--accent-fill);
  transform-origin: left center;
  transition:
    transform 0.25s var(--ease),
    background-color 0.25s var(--ease);
}
.export-progress__track.is-done .export-progress__fill {
  background: var(--positive);
}
.export-progress__track.is-indeterminate .export-progress__fill {
  width: 40%;
}
.export-drawer.is-open .export-progress__track.is-indeterminate .export-progress__fill {
  animation: export-progress-slide 1.2s ease-in-out infinite;
}
@keyframes export-progress-slide {
  0% {
    transform: translateX(-110%);
  }
  100% {
    transform: translateX(280%);
  }
}
.export-progress__meta {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--text-muted);
}
.export-progress__texts {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.export-progress__sub {
  font-size: 11px;
  color: var(--text-muted);
}
.export-progress__pct {
  font-variant-numeric: tabular-nums;
  color: var(--text);
}
@media (max-width: 640px) {
  .export-drawer__inner {
    gap: 14px;
    padding: 12px;
  }
  .export-btn {
    min-width: 0;
  }
  .export-pack {
    width: 56px;
    height: 44px;
  }
  .export-pack__card {
    width: 20px;
    height: 15px;
    margin-left: -10px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .export-drawer,
  .export-drawer__inner,
  .export-progress__fill {
    transition: none;
  }
  .export-pack__card,
  .export-progress__track.is-indeterminate .export-progress__fill {
    animation: none;
  }
  .export-check-path {
    animation: none;
    stroke-dashoffset: 0;
  }
}
.danger-zone {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.danger-zone__title {
  margin: 0;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--danger);
}
.danger-zone__row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.danger-zone__row .field {
  flex: 1 1 auto;
  min-width: 0;
}
.api-endpoint-row {
  align-items: baseline;
  gap: 16px;
}
.api-url {
  min-width: 0;
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 18px;
  color: var(--text);
  text-align: right;
  overflow-wrap: anywhere;
}
.api-config {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.api-config__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}
.api-config__actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.api-config__code {
  margin: 0;
  padding: 12px;
  max-width: 100%;
  overflow-x: auto;
  border: 1px solid var(--line);
  border-radius: var(--r-3);
  background: var(--elevated);
  color: var(--text-2);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 18px;
  tab-size: 2;
}
.api-config__code code {
  font-family: inherit;
  white-space: pre;
}
.copy-status {
  display: inline-block;
  min-width: 44px;
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
  color: var(--positive);
  white-space: nowrap;
}
.api-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.api-section__title {
  margin: 0;
  font-size: 11px;
  font-weight: 600;
  line-height: 14px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--text-muted);
}
.token-form {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}
.token-form__field {
  display: flex;
  flex-direction: column;
  flex: 1 1 220px;
  gap: 4px;
  min-width: 0;
  max-width: 360px;
}
.token-form__field .field {
  width: 100%;
}
.token-form__submit {
  flex: 0 0 auto;
}
.token-once {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  padding: 12px;
  border: 1px solid color-mix(in srgb, var(--accent) 40%, var(--line));
  border-radius: var(--r-3);
  background: var(--accent-soft);
}
.token-once__head {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.token-once__title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  line-height: 18px;
  color: var(--text);
}
.token-once__warning {
  font-size: 12px;
  line-height: 17px;
  color: var(--text-2);
}
.token-once__meta {
  font-size: 12px;
  line-height: 17px;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
.token-once__meta strong {
  font-weight: 600;
  color: var(--text-2);
}
.token-once__value {
  display: block;
  padding: 8px 12px;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 18px;
  overflow-wrap: anywhere;
  word-break: break-all;
  user-select: all;
  -webkit-user-select: all;
}
.token-once__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.token-once__copy {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.token-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.token-list__loading {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 4px 0;
}
.token-skeleton {
  display: block;
  width: 100%;
  max-width: 280px;
  height: 14px;
  border-radius: var(--r-pill);
}
.token-skeleton--short {
  max-width: 180px;
}
.token-list__empty {
  font-size: 13px;
  line-height: 18px;
  color: var(--text-muted);
}
.token-list__items {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  list-style: none;
}
.token-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--line);
}
.token-row:first-child {
  padding-top: 0;
}
.token-row:last-child {
  padding-bottom: 0;
  border-bottom: none;
}
.token-row__main {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  gap: 4px;
  min-width: 0;
}
.token-row__title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}
.token-row__name {
  font-size: 13px;
  font-weight: 500;
  line-height: 18px;
  color: var(--text);
  overflow-wrap: anywhere;
}
.token-row__prefix {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--elevated);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 16px;
  white-space: nowrap;
}
.token-row__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  font-size: 12px;
  line-height: 16px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.token-row__revoke {
  flex: 0 0 auto;
}
.profile-section__row {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  min-width: 0;
}
.profile-photo {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  flex-shrink: 0;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: var(--raised);
  color: var(--text-2);
  font-family: var(--font-display);
  font-size: 24px;
  font-weight: 700;
}
.profile-photo img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.profile-section__body {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  gap: 6px;
  min-width: 0;
}
.profile-section__name {
  font-size: 13px;
  font-weight: 500;
  line-height: 18px;
  color: var(--text);
  overflow-wrap: anywhere;
}
.profile-section__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.session-list {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  list-style: none;
}
.session-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
}
.session-row:first-child {
  padding-top: 0;
}
.session-row:last-child {
  padding-bottom: 0;
  border-bottom: none;
}
.session-row__icon {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
  color: var(--text-muted);
}
.session-row--current .session-row__icon {
  border-color: color-mix(in srgb, var(--accent) 40%, var(--line));
  background: var(--accent-soft);
  color: var(--accent);
}
.session-row__main {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  gap: 4px;
  min-width: 0;
}
.session-row__title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}
.session-row__device {
  font-size: 13px;
  font-weight: 500;
  line-height: 18px;
  color: var(--text);
  overflow-wrap: anywhere;
}
.session-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 8px;
  border: 1px solid color-mix(in srgb, var(--accent) 40%, var(--line));
  border-radius: var(--r-pill);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 11px;
  font-weight: 500;
  line-height: 16px;
  white-space: nowrap;
}
.session-row__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  font-size: 12px;
  line-height: 16px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.session-row__meta-item + .session-row__meta-item::before {
  content: '·';
  margin-right: 8px;
}
.session-list__loading {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 4px 0;
}
.session-list__empty {
  font-size: 13px;
  line-height: 18px;
  color: var(--text-muted);
}
.session-list__error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.session-row__signout {
  flex-shrink: 0;
  align-self: center;
}
.session-list__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
@media (max-width: 599px) {
  .api-endpoint-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }
  .api-url {
    text-align: left;
  }
  /* The token field's 220px basis plus the button cannot share a phone row. */
  .token-form {
    flex-direction: column;
    align-items: stretch;
  }
  .token-form__field {
    flex: 0 0 auto;
    max-width: none;
  }
}
/* The rail plus 28px gutters leaves ~250px per column at tablet widths, so the
   two-column grid only earns its place from 900px up: there the rail shell
   holds 748px of content, which is 366px per card — wide enough for the
   Account and Appearance cards to sit side by side as they do on desktop. */
@media (max-width: 899px) {
  .settings__grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (hover: none) {
  .btn {
    min-height: 44px;
  }
  input.field,
  select.field {
    height: 44px;
  }
}
.theme-modes {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.theme-mode {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 36px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  background: transparent;
  color: var(--text-2);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition:
    background-color var(--dur-1) var(--ease),
    border-color var(--dur-1) var(--ease),
    color var(--dur-1) var(--ease);
}
.theme-mode:hover {
  background: var(--elevated);
  border-color: var(--line-strong);
  color: var(--text);
}
.theme-mode.is-on {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--text);
}
.theme-mode:focus-visible,
.theme-custom__color:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.theme-custom {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 16px;
  margin-top: 12px;
}
.theme-custom__field {
  display: grid;
  gap: 6px;
}
.theme-custom__color {
  width: 52px;
  height: 36px;
  padding: 2px;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
  cursor: pointer;
}
.theme-custom__base {
  display: flex;
  gap: 8px;
}
.theme-custom__base .btn.is-on {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--text);
}
/* After the base rules above so the touch sizes actually win the cascade. */
@media (hover: none) {
  .theme-mode {
    min-height: 44px;
  }
  .theme-custom__color {
    height: 44px;
  }
}
</style>
