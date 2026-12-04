(() => {
  const root = document.querySelector("[data-notifications-root]");
  if (!root) return;

  const trigger = root.querySelector(".notification-trigger");
  const panel = root.querySelector("[data-notification-panel]");
  const count = root.querySelector("[data-notification-count]");
  const list = root.querySelector("[data-notification-list]");
  const feedback = root.querySelector("[data-notification-feedback]");
  const readAll = root.querySelector("[data-notification-read-all]");
  let loading = false;

  const setFeedback = (message) => { feedback.textContent = message || ""; };
  const formatDate = (value) => {
    if (!value) return "";
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString([], {dateStyle:"medium", timeStyle:"short"});
  };
  const updateCount = (value) => {
    const total = Math.max(0, Number(value) || 0);
    count.textContent = total > 99 ? "99+" : String(total);
    count.hidden = total === 0;
    readAll.disabled = total === 0;
  };
  const render = (items) => {
    list.replaceChildren();
    if (!items.length) {
      setFeedback("You're all caught up. New appointment updates will appear here.");
      return;
    }
    setFeedback("");
    items.forEach((item) => {
      const article = document.createElement("article");
      article.className = "notification-item" + (item.is_read ? "" : " is-unread");
      const heading = document.createElement("h3");
      heading.textContent = item.title || "MamaCare update";
      const message = document.createElement("p");
      message.textContent = item.message || "";
      const time = document.createElement("time");
      time.textContent = formatDate(item.created_at);
      const mark = document.createElement("button");
      mark.type = "button";
      mark.textContent = item.is_read ? "" : "Mark read";
      mark.disabled = Boolean(item.is_read);
      mark.setAttribute("aria-label", "Mark notification as read");
      mark.addEventListener("click", async () => {
        mark.disabled = true;
        try {
          const response = await fetch("/api/notifications/" + encodeURIComponent(item.id) + "/read", {
            method:"POST", headers:{"Accept":"application/json"}
          });
          if (!response.ok) throw new Error("Could not update this notification.");
          await loadNotifications();
        } catch (error) {
          mark.disabled = false;
          setFeedback(error.message);
        }
      });
      article.append(heading, message, time, mark);
      list.append(article);
    });
  };
  const loadNotifications = async () => {
    if (loading) return;
    loading = true;
    setFeedback("Loading your updates…");
    try {
      const response = await fetch("/api/notifications", {headers:{"Accept":"application/json"}});
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        updateCount(0);
        list.replaceChildren();
        setFeedback("Sign in to view notifications. Your appointment updates are saved to your account.");
        readAll.disabled = true;
        return;
      }
      if (!response.ok) throw new Error(data.error || "Notifications are temporarily unavailable.");
      updateCount(data.unread_count);
      render(Array.isArray(data.notifications) ? data.notifications : []);
    } catch (error) {
      setFeedback(error.message || "Notifications are temporarily unavailable.");
    } finally {
      loading = false;
    }
  };

  trigger.addEventListener("click", async () => {
    const isOpen = !panel.hidden;
    panel.hidden = isOpen;
    trigger.setAttribute("aria-expanded", String(!isOpen));
    if (!isOpen) await loadNotifications();
  });
  readAll.addEventListener("click", async () => {
    readAll.disabled = true;
    try {
      const response = await fetch("/api/notifications/read-all", {
        method:"POST", headers:{"Accept":"application/json"}
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "Could not mark notifications as read.");
      await loadNotifications();
    } catch (error) {
      setFeedback(error.message);
      readAll.disabled = false;
    }
  });
  document.addEventListener("click", (event) => {
    if (!root.contains(event.target) && !panel.hidden) {
      panel.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
    }
  });
  loadNotifications();
})();