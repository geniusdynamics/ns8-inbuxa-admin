<template>
  <cv-grid fullWidth>
    <cv-row>
      <cv-column class="page-title"
        ><h2>{{ $t("status.title") }}</h2></cv-column
      >
    </cv-row>
    <cv-row v-if="error">
      <cv-column>
        <NsInlineNotification
          kind="error"
          :title="error"
          :showCloseButton="false"
        />
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="$t('settings.console')"
          :description="config.admin_url || $t('status.not_configured')"
          :loading="loading"
        >
          <template slot="content">
            <cv-link
              v-if="config.admin_url"
              :href="config.admin_url"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ $t("status.open_webapp") }}
            </cv-link>
            <NsButton
              v-else
              kind="ghost"
              @click="goToAppPage(instanceName, 'settings')"
            >
              {{ $t("status.configure") }}
            </NsButton>
          </template>
        </NsInfoCard>
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="$t('status.health')"
          :description="$t(`status.${health}`)"
          :loading="loading"
        />
      </cv-column>
      <cv-column :md="4" :max="4">
        <NsInfoCard
          light
          :title="$t('status.pairing')"
          :description="$t(`status.${config.pairing_state || 'unpaired'}`)"
          :loading="loading"
        >
          <template v-if="config.server_url" slot="content">{{
            config.server_url
          }}</template>
        </NsInfoCard>
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column>
        <NsButton kind="ghost" :disabled="loading" @click="refresh">{{
          $t("status.refresh")
        }}</NsButton>
      </cv-column>
    </cv-row>
  </cv-grid>
</template>

<script>
import ModuleTask from "../module-task";

export default {
  name: "Status",
  mixins: [ModuleTask],
  pageTitle() {
    return `${this.$t("status.title")} - ${this.appName}`;
  },
  data() {
    return { q: { page: "status" }, config: {}, loading: false, error: "" };
  },
  computed: {
    health() {
      if (!this.config.configured) {
        return "not_configured";
      }
      return this.config.healthy ? "healthy" : "unhealthy";
    },
  },
  created() {
    this.refresh();
  },
  methods: {
    async refresh() {
      this.loading = true;
      this.error = "";
      try {
        this.config = await this.runModuleTask("get-configuration");
      } catch {
        this.error = this.$t("error.cannot_retrieve_configuration");
      } finally {
        this.loading = false;
      }
    },
  },
};
</script>
