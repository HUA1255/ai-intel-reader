// Local installations only run the application and renderer built from this source tree.
export const appUpdaterConfig = {
  enableRenderHotUpdate: false,
  enableCoreUpdate: false,
  enableAppUpdate: false,
  enableDistributionStoreUpdate: false,

  app: {
    autoCheckUpdate: false,
    autoDownloadUpdate: false,
    checkUpdateInterval: 15 * 60 * 1000,
  },
}
