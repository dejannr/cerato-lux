import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({plugins:[react()],base:'/preview/cerato_lux/',server:{host:'127.0.0.1',port:5173,strictPort:true,allowedHosts:['dev.ceratosystems.com']}});
