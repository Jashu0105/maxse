"use strict";

(function () {
  function extractToken() {
    var hash = window.location.hash || "";
    var match = hash.match(/token=([^&]+)/);
    var token = match ? decodeURIComponent(match[1]) : "";
    if (hash) {
      window.history.replaceState(
        null,
        "",
        window.location.pathname + window.location.search
      );
    }
    return token;
  }

  var token = extractToken();
  var nextIndex = 0;
  var activeAssistantNode = null;

  var modelBadge = document.getElementById("model-badge");
  var modelName = document.getElementById("model-name");
  var googleStatus = document.getElementById("google-status");
  var googleSigninBtn = document.getElementById("google-signin-btn");
  var googleCancelBtn = document.getElementById("google-cancel-btn");
  var googleSignoutBtn = document.getElementById("google-signout-btn");
  var desktopCheckbox = document.getElementById("desktop-checkbox");
  var newChatBtn = document.getElementById("new-chat-btn");
  var stopBtn = document.getElementById("stop-btn");
  var transcript = document.getElementById("transcript");
  var approvalsBox = document.getElementById("approvals");
  var taskForm = document.getElementById("task-form");
  var taskInput = document.getElementById("task-input");
  var sendBtn = document.getElementById("send-btn");

  function apiFetch(path, options) {
    var opts = options || {};
    var headers = Object.assign({}, opts.headers || {}, {
      "X-Maxse-Token": token
    });
    if (opts.body !== undefined && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    return fetch(path, Object.assign({}, opts, { headers: headers }));
  }

  function appendEntry(kind, text) {
    var div = document.createElement("div");
    div.className = "entry " + kind;
    div.textContent = text;
    transcript.appendChild(div);
    transcript.scrollTop = transcript.scrollHeight;
    return div;
  }

  function updateGoogleUi(google) {
    if (!google.configured) {
      googleStatus.textContent = "Google: not configured";
      googleSigninBtn.hidden = false;
      googleSigninBtn.disabled = true;
      googleCancelBtn.hidden = true;
      googleSignoutBtn.hidden = true;
      return;
    }
    if (google.waiting) {
      googleStatus.textContent = "Google: waiting for sign-in...";
      googleSigninBtn.hidden = true;
      googleCancelBtn.hidden = false;
      googleSignoutBtn.hidden = true;
      return;
    }
    if (google.signed_in) {
      googleStatus.textContent = "Google: signed in";
      googleSigninBtn.hidden = true;
      googleCancelBtn.hidden = true;
      googleSignoutBtn.hidden = false;
      return;
    }
    googleStatus.textContent = "Google: signed out";
    googleSigninBtn.hidden = false;
    googleSigninBtn.disabled = false;
    googleCancelBtn.hidden = true;
    googleSignoutBtn.hidden = true;
  }

  function setBusy(busy) {
    stopBtn.disabled = !busy;
    sendBtn.disabled = busy;
    newChatBtn.disabled = busy;
  }

  function refreshStatus() {
    return apiFetch("/api/status")
      .then(function (resp) { return resp.json(); })
      .then(function (data) {
        modelBadge.textContent = data.cloud ? "Cloud model" : "Local model";
        modelBadge.className = data.cloud ? "badge cloud" : "badge";
        modelName.textContent = data.provider + " / " + data.model;
        desktopCheckbox.checked = Boolean(data.desktop);
        setBusy(Boolean(data.busy));
        if (data.google) {
          updateGoogleUi(data.google);
        }
      })
      .catch(function () {});
  }

  function renderApproval(ev) {
    var card = document.createElement("div");
    card.className = "approval-card";
    card.setAttribute("data-approval-id", ev.id);

    var label = document.createElement("div");
    label.textContent = "[" + ev.risk + "] " + ev.summary;

    var actions = document.createElement("div");
    actions.className = "approval-actions";

    var allowBtn = document.createElement("button");
    allowBtn.type = "button";
    allowBtn.className = "btn btn-allow";
    allowBtn.textContent = "Allow";
    allowBtn.addEventListener("click", function () {
      apiFetch("/api/approval", {
        method: "POST",
        body: JSON.stringify({ id: ev.id, allow: true })
      });
    });

    var denyBtn = document.createElement("button");
    denyBtn.type = "button";
    denyBtn.className = "btn btn-danger";
    denyBtn.textContent = "Deny";
    denyBtn.addEventListener("click", function () {
      apiFetch("/api/approval", {
        method: "POST",
        body: JSON.stringify({ id: ev.id, allow: false })
      });
    });

    actions.appendChild(allowBtn);
    actions.appendChild(denyBtn);
    card.appendChild(label);
    card.appendChild(actions);
    approvalsBox.appendChild(card);
  }

  function removeApproval(id) {
    var cards = approvalsBox.querySelectorAll("[data-approval-id]");
    for (var i = 0; i < cards.length; i += 1) {
      if (cards[i].getAttribute("data-approval-id") === id) {
        cards[i].remove();
      }
    }
  }

  function handleEvent(ev) {
    if (ev.kind === "text") {
      if (!activeAssistantNode) {
        activeAssistantNode = appendEntry("assistant", "");
      }
      activeAssistantNode.textContent += ev.text;
      transcript.scrollTop = transcript.scrollHeight;
    } else if (ev.kind === "step") {
      activeAssistantNode = null;
      appendEntry("step", ev.text);
    } else if (ev.kind === "approval") {
      renderApproval(ev);
    } else if (ev.kind === "approval_done") {
      removeApproval(ev.id);
    } else if (ev.kind === "done") {
      activeAssistantNode = null;
      setBusy(false);
      appendEntry("step", "Finished (" + ev.stopped + ", " + ev.steps + " steps)");
    } else if (ev.kind === "error") {
      activeAssistantNode = null;
      setBusy(false);
      appendEntry("error", ev.text);
    } else if (ev.kind === "status") {
      setBusy(ev.state === "running");
    } else if (ev.kind === "cleared") {
      transcript.textContent = "";
      approvalsBox.textContent = "";
      activeAssistantNode = null;
    } else if (ev.kind === "google") {
      if (ev.state === "error" && ev.text) {
        appendEntry("error", ev.text);
      }
      refreshStatus();
    }
  }

  function pollEvents() {
    apiFetch("/api/events?since=" + nextIndex)
      .then(function (resp) { return resp.json(); })
      .then(function (data) {
        var events = data.events || [];
        for (var i = 0; i < events.length; i += 1) {
          handleEvent(events[i]);
          nextIndex = events[i].index + 1;
        }
      })
      .catch(function () {})
      .finally(function () {
        window.setTimeout(pollEvents, 250);
      });
  }

  taskForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var text = taskInput.value.trim();
    if (!text) {
      return;
    }
    taskInput.value = "";
    appendEntry("user", text);
    activeAssistantNode = null;
    apiFetch("/api/task", {
      method: "POST",
      body: JSON.stringify({ task: text })
    }).then(function (resp) {
      if (!resp.ok) {
        return resp.json().then(function (err) {
          appendEntry("error", err.error || "Could not start task");
        });
      }
      setBusy(true);
      return null;
    });
  });

  stopBtn.addEventListener("click", function () {
    apiFetch("/api/stop", { method: "POST", body: "{}" });
  });

  newChatBtn.addEventListener("click", function () {
    apiFetch("/api/clear", { method: "POST", body: "{}" });
  });

  desktopCheckbox.addEventListener("change", function () {
    apiFetch("/api/desktop", {
      method: "POST",
      body: JSON.stringify({ enabled: desktopCheckbox.checked })
    });
  });

  googleSigninBtn.addEventListener("click", function () {
    apiFetch("/api/google/signin", { method: "POST", body: "{}" })
      .then(function (resp) {
        if (!resp.ok) {
          return resp.json().then(function (err) {
            appendEntry("error", err.error || "Google sign-in failed");
          });
        }
        return refreshStatus();
      });
  });

  googleCancelBtn.addEventListener("click", function () {
    apiFetch("/api/google/cancel", { method: "POST", body: "{}" });
  });

  googleSignoutBtn.addEventListener("click", function () {
    apiFetch("/api/google/signout", { method: "POST", body: "{}" });
  });

  refreshStatus().then(pollEvents);
})();
