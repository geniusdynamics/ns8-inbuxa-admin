import { mapState } from "vuex";
import {
  PageTitleService,
  QueryParamService,
  TaskService,
  UtilService,
} from "@nethserver/ns8-ui-lib";

export default {
  mixins: [PageTitleService, QueryParamService, TaskService, UtilService],
  data() {
    return { urlCheckInterval: null, pendingTasks: new Set() };
  },
  computed: {
    ...mapState(["appName", "core", "instanceName"]),
  },
  beforeRouteEnter(to, from, next) {
    next((vm) => {
      vm.watchQueryData(vm);
      vm.urlCheckInterval = vm.initUrlBindingForApp(vm, vm.q.page);
    });
  },
  beforeDestroy() {
    clearInterval(this.urlCheckInterval);
    this.pendingTasks.forEach((cancel) => cancel());
  },
  methods: {
    runModuleTask(action, data = {}, hidden = true) {
      return new Promise((resolve, reject) => {
        const bus = this.core.$root;
        const id = this.getUuid();
        const events = {
          completed: (_, result) => settle(resolve, result.output),
          aborted: () => settle(reject, []),
          "validation-failed": (errors) => settle(reject, errors),
        };
        const eventName = (event) => `${action}-${event}-${id}`;
        const cancel = () => settle(reject, []);
        const settle = (callback, value) => {
          this.pendingTasks.delete(cancel);
          for (const [event, handler] of Object.entries(events)) {
            bus.$off(eventName(event), handler);
          }
          callback(value);
        };
        this.pendingTasks.add(cancel);
        for (const [event, handler] of Object.entries(events)) {
          bus.$on(eventName(event), handler);
        }
        this.createModuleTaskForApp(this.instanceName, {
          action,
          data,
          extra: {
            title: this.$t(`action.${action}`),
            eventId: id,
            isNotificationHidden: hidden,
          },
        }).catch(() => settle(reject, []));
      });
    },
  },
};
