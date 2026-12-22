const { app } = require("electron")
const { join } = require("node:path")
const { launch } = require("./application.cjs")

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  void launch({ web: join(__dirname, "web") })
}
