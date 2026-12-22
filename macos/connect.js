const form = document.querySelector("form")
const server = document.querySelector("#origin")
const token = document.querySelector("#token")
const statusLine = document.querySelector("[role=status]")
const message = {
  setup: "钥匙串保护本机加密密钥。下次打开时会自动连接。",
  address: "请填写 HTTPS 根地址，不含账号、路径或参数。",
  denied: "令牌无效或没有个人阅读权限，请重新输入。",
  expired: "登录已失效，请输入新的个人阅读令牌。",
  locked: "无法读取或保存加密设置。请检查钥匙串权限，必要时忘记连接后重新登录。",
  forgotten: "已忘记连接，已移除本机保存的服务器和令牌。",
  offline: "无法连接，请检查服务器、私网和 HTTPS 证书。",
  incompatible: "未找到阅读服务，请核对服务器地址。",
}
let timeout
let delay = 3
function cancelRetry() {
  clearTimeout(timeout)
  if (statusLine.textContent.includes("自动重试")) statusLine.textContent = message.offline
}
async function run(action) {
  cancelRetry()
  const controls = document.querySelectorAll("input,button")
  controls.forEach((control) => {
    control.disabled = true
  })
  statusLine.textContent = action === "forget" ? "正在移除…" : "正在检查连接…"
  const input = action === "connect" ? { origin: server.value, token: token.value } : undefined
  token.value = ""
  const result = await window.reader.setup(action, input).catch(() => ({ state: "error" }))
  controls.forEach((control) => {
    control.disabled = false
  })
  if (result.origin) server.value = result.origin
  if (result.state === "forgotten") server.value = ""
  const state =
    action === "describe" && location.hash === "#expired" && result.origin
      ? "expired"
      : result.state
  statusLine.textContent = message[state] ?? "请重新打开连接设置。"
  if (state === "offline" && action === "restore") {
    statusLine.textContent += " " + delay + " 秒后自动重试。"
    timeout = setTimeout(() => run("restore"), delay * 1000)
    delay = Math.min(60, delay * 2)
  }
}
form.oninput = (event) => {
  cancelRetry()
  if (event.target === server) token.value = ""
}
form.onsubmit = (event) => {
  event.preventDefault()
  void run("connect")
}
document.querySelector("#forget").onclick = () => run("forget")
document.querySelector("#retry").onclick = () => run("restore")
void run(location.hash === "#auto" ? "restore" : "describe")
