<template>
  <cv-grid fullWidth>
    <cv-row>
      <cv-column class="page-title"
        ><h2>{{ $t("settings.title") }}</h2></cv-column
      >
    </cv-row>
    <cv-row>
      <cv-column>
        <NsInlineNotification
          v-if="error"
          kind="error"
          :title="error"
          :showCloseButton="false"
          class="spaced"
        />
        <NsTile light>
          <cv-form @submit.prevent="save">
            <h3 class="spaced">{{ $t("settings.console") }}</h3>
            <NsCheckbox
              v-model="form.replica"
              :label="$t('settings.replica')"
              :disabled="busy"
              class="spaced"
            />
            <p v-if="form.replica" class="spaced">
              {{ $t("settings.replica_hint") }}
            </p>
            <NsTextInput
              ref="host"
              v-model.trim="form.host"
              :label="$t('settings.host')"
              :invalid-message="fieldErrors.host"
              :disabled="busy"
              placeholder="admin.example.org"
              class="spaced"
            />
            <NsToggle
              v-model="form.http2https"
              :label="$t('settings.http_to_https')"
              :disabled="busy"
              class="spaced"
            />
            <NsToggle
              v-model="form.lets_encrypt"
              :label="core.$t('apps_lets_encrypt.request_https_certificate')"
              :disabled="busy"
              class="spaced"
            />
            <NsTextInput
              ref="admin_url"
              v-model.trim="form.admin_url"
              :label="$t('settings.admin_url')"
              :helper-text="
                $t(
                  form.replica
                    ? 'settings.replica_origin'
                    : 'settings.admin_url_hint'
                )
              "
              :invalid-message="fieldErrors.admin_url"
              :disabled="busy"
              placeholder="https://admin.example.org"
              class="spaced"
            />
            <h3 class="spaced">{{ $t("settings.mail_server") }}</h3>
            <p class="spaced">{{ $t("settings.compatibility") }}</p>
            <cv-select
              v-model="form.server_mode"
              :label="$t('settings.server_mode')"
              :disabled="busy"
              class="spaced"
            >
              <cv-select-option value="discovered">{{
                $t("settings.discovered")
              }}</cv-select-option>
              <cv-select-option value="manual">{{
                $t("settings.manual")
              }}</cv-select-option>
            </cv-select>
            <template v-if="form.server_mode === 'discovered'">
              <NsComboBox
                ref="mail_server"
                v-model="form.mail_server"
                :title="$t('settings.mail_server')"
                :label="$t('settings.choose_server')"
                :options="serverOptions"
                :invalid-message="fieldErrors.mail_server"
                :disabled="busy"
                class="spaced"
              />
              <p v-if="!servers.length && !busy" class="spaced">
                {{ $t("settings.no_servers") }}
              </p>
              <NsButton
                type="button"
                kind="ghost"
                :disabled="busy"
                @click="refreshServers"
              >
                {{ $t("settings.refresh_servers") }}
              </NsButton>
            </template>
            <NsTextInput
              v-else
              ref="server_url"
              v-model.trim="form.server_url"
              :label="$t('settings.server_url')"
              :invalid-message="fieldErrors.server_url"
              :disabled="busy"
              placeholder="https://mail.example.org"
              class="spaced"
            />
            <cv-select
              v-if="!form.replica"
              v-model="form.pairing_mode"
              :label="$t('settings.pairing_mode')"
              :disabled="busy"
              class="spaced"
            >
              <cv-select-option v-for="mode in modes" :key="mode" :value="mode">
                {{ $t(`settings.mode_${mode}`) }}
              </cv-select-option>
            </cv-select>
            <NsButton
              type="submit"
              kind="primary"
              :disabled="busy || !loaded"
              >{{ $t("settings.save") }}</NsButton
            >
          </cv-form>
        </NsTile>
      </cv-column>
    </cv-row>
    <cv-row v-if="saved.configured">
      <cv-column>
        <NsTile light class="pairing">
          <h3 class="spaced">{{ $t("settings.pairing_mode") }}</h3>
          <p class="spaced">{{ $t(`status.${saved.pairing_state}`) }}</p>
          <p class="spaced">{{ $t("settings.external_pairing") }}</p>
          <template v-if="credentialName">
            <p class="spaced">
              {{
                $t(
                  saved[`has_${credentialName}`]
                    ? "settings.credential_saved"
                    : "settings.credential_not_saved"
                )
              }}
            </p>
            <p class="spaced">{{ $t("settings.credential_hint") }}</p>
            <p class="spaced">
              <code>{{ credentialCommand }}</code>
            </p>
            <NsCheckbox
              v-model="replace"
              :label="$t('settings.replace')"
              :disabled="busy"
              class="spaced"
            />
          </template>
          <NsButton kind="secondary" :disabled="busy || dirty" @click="pair">
            {{ $t("action.pair-server") }}
          </NsButton>
          <p v-if="dirty" class="spaced">
            {{ $t("settings.save_before_pair") }}
          </p>
          <p class="spaced console-link">
            <cv-link
              :href="saved.admin_url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ $t("status.open_webapp") }}
            </cv-link>
          </p>
          <p>{{ $t("settings.directory_wizard") }}</p>
        </NsTile>
      </cv-column>
    </cv-row>
  </cv-grid>
</template>

<script>
import ModuleTask from "../module-task";

const initialForm = {
  host: "",
  http2https: true,
  lets_encrypt: false,
  admin_url: "",
  server_mode: "discovered",
  mail_server: "",
  server_url: "",
  pairing_mode: "frontends_only",
  replica: false,
};

export default {
  name: "Settings",
  mixins: [ModuleTask],
  pageTitle() {
    return `${this.$t("settings.title")} - ${this.appName}`;
  },
  data() {
    return {
      q: { page: "settings" },
      form: { ...initialForm },
      saved: {},
      servers: [],
      modes: ["frontends_only", "api_key", "bootstrap"],
      busy: true,
      loaded: false,
      error: "",
      fieldErrors: {},
      replace: false,
    };
  },
  computed: {
    serverOptions() {
      return this.servers.map((server) => ({
        name: server.module_id,
        label: [server.label, server.url, ...server.domains].join(" · "),
        value: server.module_uuid,
      }));
    },
    dirty() {
      return Object.keys(this.form).some(
        (field) => this.form[field] !== this.saved[field]
      );
    },
    credentialName() {
      return { api_key: "api_key", bootstrap: "recovery_admin" }[
        this.saved.pairing_mode
      ];
    },
    credentialCommand() {
      return `runagent -m ${this.instanceName} inbuxa-admin-credential ${this.credentialName} < /path/to/private-file`;
    },
  },
  async created() {
    await Promise.all([this.loadConfiguration(), this.loadServers()]);
    this.busy = false;
  },
  methods: {
    async loadConfiguration() {
      try {
        this.saved = await this.runModuleTask("get-configuration");
        for (const field of Object.keys(initialForm)) {
          this.form[field] = this.saved[field];
        }
        this.loaded = true;
      } catch {
        this.error = this.$t("error.cannot_retrieve_configuration");
      }
    },
    async loadServers() {
      try {
        const result = await this.runModuleTask("get-defaults");
        this.servers = result.servers;
      } catch {
        this.error = this.$t("error.cannot_discover_servers");
      }
    },
    async refreshServers() {
      this.busy = true;
      this.error = "";
      await this.loadServers();
      this.busy = false;
    },
    showFailure(errors) {
      if (!Array.isArray(errors) || !errors.length) {
        this.error = this.$t("error.generic_error");
        return;
      }
      const messages = errors.map(({ parameter, error }) => {
        const key = `error.${error}`;
        const message =
          this.$te(key) || this.$te(key, "en")
            ? this.$t(key)
            : this.$t("error.validation_error");
        this.$set(this.fieldErrors, parameter, message);
        return message;
      });
      this.error = messages.join(" ");
      if (this.$refs[errors[0].parameter]) {
        this.focusElement(errors[0].parameter);
      }
    },
    async save() {
      this.busy = true;
      this.fieldErrors = {};
      this.error = "";
      try {
        const data = { ...this.form };
        if (data.replica) {
          data.pairing_mode = "frontends_only";
        }
        await this.runModuleTask("configure-module", data, false);
        await this.loadConfiguration();
      } catch (errors) {
        this.showFailure(errors);
      } finally {
        this.busy = false;
      }
    },
    async pair() {
      this.busy = true;
      this.error = "";
      this.fieldErrors = {};
      try {
        await this.runModuleTask(
          "pair-server",
          { replace: this.replace },
          false
        );
      } catch (errors) {
        this.showFailure(errors);
      } finally {
        this.replace = false;
        await this.loadConfiguration();
        this.busy = false;
      }
    },
  },
};
</script>

<style scoped lang="scss">
@import "../styles/carbon-utils";

.spaced {
  margin-bottom: $spacing-05;
}
.pairing,
.console-link {
  margin-top: $spacing-06;
}
</style>
