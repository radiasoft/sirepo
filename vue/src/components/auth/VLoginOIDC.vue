<template>
    <div class="row">
        <div class="col-sm-6 offset-sm-3">
            <VWell>Redirecting to Single Sign-On. Please wait...</VWell>
        </div>
    </div>
</template>

<script setup>
 import VWell from '@/components/layout/VWell.vue';
 import { onMounted } from 'vue';
 import { uri } from '@/services/uri.js';

 onMounted(() => {
     window.location = uri.format('authOidcLogin');
 });
</script>
