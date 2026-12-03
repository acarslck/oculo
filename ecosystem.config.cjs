module.exports = {
  apps: [
    {
      name: "oculo-web",
      script: "server.mjs",
      cwd: __dirname,
      instances: 1,
      exec_mode: "fork",
      env: {
        NODE_ENV: "production",
        HOST: "127.0.0.1",
        PORT: "3000",
        GIT_PULL_ON_START: "true",
        INSTALL_ON_START: "true",
        BUILD_ON_START: "true"
      }
    }
  ]
};
