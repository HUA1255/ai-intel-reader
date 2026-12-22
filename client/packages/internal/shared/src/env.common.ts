export const DEFAULT_VALUES = {
  PROD: {
    API_URL: "https://api.folo.is",
    OTA_URL: "https://ota.folo.is",
    WEB_URL: "https://app.folo.is",
    INBOXES_EMAIL: "@follow.re",
    FIREBASE_CONFIG: "",
    RECAPTCHA_V3_SITE_KEY: "",

    POSTHOG_KEY: "",
    POSTHOG_HOST: "https://us.posthog.com",
  },
  // There is no dev environment: dev builds use the production API and web app.
  DEV: {
    API_URL: "https://api.folo.is",
    OTA_URL: "https://ota.folo.is",
    WEB_URL: "https://app.folo.is",
    INBOXES_EMAIL: "@follow.re",
  },
  STAGING: {
    API_URL: "https://api.folo.is",
    OTA_URL: "https://ota.folo.is",
    WEB_URL: "https://staging.follow.is",
    INBOXES_EMAIL: "@follow.re",
    POSTHOG_KEY: "",
    POSTHOG_HOST: "https://us.posthog.com",
  },
  LOCAL: {
    API_URL: "http://localhost:3000",
    OTA_URL: "http://localhost:8787",
    WEB_URL: "http://localhost:2233",
    INBOXES_EMAIL: "@follow.re",
  },
}
