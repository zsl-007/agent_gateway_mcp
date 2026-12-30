(() => {
  const form = document.getElementById("login-form");
  const switchButton = document.getElementById("switch-mode");
  const title = document.getElementById("auth-title");
  const submit = document.getElementById("auth-submit");
  const error = document.getElementById("auth-error");
  const displayWrap = document.getElementById("display-name-wrap");
  const switchCopy = document.getElementById("switch-copy");
  let registerMode = false;

  switchButton.addEventListener("click", () => {
    registerMode = !registerMode;
    title.textContent = registerMode ? "创建工作空间账户" : "登录你的工作空间";
    submit.textContent = registerMode ? "注册并登录" : "登录";
    displayWrap.classList.toggle("hidden", !registerMode);
    switchCopy.textContent = registerMode ? "已经有账户？" : "还没有账户？";
    switchButton.textContent = registerMode ? "返回登录" : "创建账户";
    form.elements.password.autocomplete = registerMode ? "new-password" : "current-password";
    error.textContent = "";
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.textContent = "";
    submit.disabled = true;
    try {
      const payload = {
        username: form.elements.username.value.trim(),
        password: form.elements.password.value
      };
      if (registerMode) payload.display_name = form.elements.display_name.value.trim() || null;
      await gatewayApi(registerMode ? "/auth/register" : "/auth/login", { method: "POST", body: payload });
      window.location.assign("/");
    } catch (err) {
      error.textContent = err.message;
    } finally {
      submit.disabled = false;
    }
  });
})();