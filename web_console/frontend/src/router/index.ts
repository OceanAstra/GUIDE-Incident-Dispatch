import { createRouter, createWebHashHistory } from 'vue-router';
import IndustrialLightConsole from '../views/IndustrialLightConsole.vue';

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/',
      name: 'console',
      component: IndustrialLightConsole,
    },
  ],
});

export default router;
