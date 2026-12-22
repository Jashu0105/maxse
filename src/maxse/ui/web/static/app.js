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
  var visionBadge = document.getElementById("vision-badge");
  var modelName = document.getElementById("model-name");
  var googleStatus = document.getElementById("google-status");
  var googleSigninBtn = document.getElementById("google-signin-btn");
  var googleCancelBtn = document.getElementById("google-cancel-btn");
  var googleSignoutBtn = document.getElementById("google-signout-btn");
  var outlookStatus = document.getElementById("outlook-status");
  var outlookSigninBtn = document.getElementById("outlook-signin-btn");
  var outlookCancelBtn = document.getElementById("outlook-cancel-btn");
  var outlookSignoutBtn = document.getElementById("outlook-signout-btn");
  var desktopCheckbox = document.getElementById("desktop-checkbox");
  var speakCheckbox = document.getElementById("speak-checkbox");
  var newChatBtn = document.getElementById("new-chat-btn");
  var stopBtn = document.getElementById("stop-btn");
  var transcript = document.getElementById("transcript");
  var approvalsBox = document.getElementById("approvals");
  var voiceStatus = document.getElementById("voice-status");
  var voiceBtn = document.getElementById("voice-btn");
  var voiceLiveBtn = document.getElementById("voice-live-btn");
  var voiceStopBtn = document.getElementById("voice-stop-btn");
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

  function updateConnectorUi(statusEl, signinBtn, cancelBtn, signoutBtn, label, info) {
    if (!info.configured) {
      statusEl.textContent = label + ": not configured";
      signinBtn.hidden = false;
      signinBtn.disabled = true;
      cancelBtn.hidden = true;
      signoutBtn.hidden = true;
      return;
    }
    if (info.waiting) {
      statusEl.textContent = label + ": waiting for sign-in...";
      signinBtn.hidden = true;
      cancelBtn.hidden = false;
      signoutBtn.hidden = true;
      return;
    }
    if (info.signed_in) {
      statusEl.textContent = label + ": signed in";
      signinBtn.hidden = true;
      cancelBtn.hidden = true;
      signoutBtn.hidden = false;
      return;
    }
    statusEl.textContent = label + ": signed out";
    signinBtn.hidden = false;
    signinBtn.disabled = false;
    cancelBtn.hidden = true;
    signoutBtn.hidden = true;
  }

  function updateVisionUi(vision) {
    if (vision && vision.allowed) {
      visionBadge.textContent = "Screen vision: local (" + (vision.model || "default") + ")";
      visionBadge.className = "badge";
      return;
    }
    visionBadge.textContent = "Screen vision: off (local only)";
    visionBadge.className = "badge muted";
  }

  function updateVoiceUi(voice) {
    var listening = Boolean(voice.listening);
    voiceBtn.disabled = listening;
    voiceLiveBtn.disabled = listening;
    voiceStopBtn.hidden = !listening;
    speakCheckbox.checked = Boolean(voice.speak_enabled);
    speakCheckbox.disabled = !voice.speak_supported;
    speakCheckbox.title = voice.speak_supported
      ? "Read assistant replies aloud"
      : "Spoken replies are only available on macOS and Windows for now";
    if (listening) {
      voiceStatus.textContent = voice.live
        ? "Live voice active (hands-free)..."
        : "Listening for one utterance...";
    }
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
          updateConnectorUi(
            googleStatus,
            googleSigninBtn,
            googleCancelBtn,
            googleSignoutBtn,
            "Google",
            data.google
          );
        }
        if (data.outlook) {
          updateConnectorUi(
            outlookStatus,
            outlookSigninBtn,
            outlookCancelBtn,
            outlookSignoutBtn,
            "Outlook",
            data.outlook
          );
        }
        if (data.voice) {
          updateVoiceUi(data.voice);
        }
        updateVisionUi(data.screen_vision);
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

  function handleVoiceEvent(ev) {
    if (ev.state === "listening") {
      voiceStatus.textContent = ev.live
        ? "Live voice active (hands-free)..."
        : "Listening for one utterance...";
      refreshStatus();
    } else if (ev.state === "transcribing") {
      voiceStatus.textContent = "Transcribing locally...";
    } else if (ev.state === "transcript") {
      if (ev.live) {
        appendEntry("user", ev.text || "");
        activeAssistantNode = null;
      } else {
        taskInput.value = ev.text || "";
        taskInput.focus();
        voiceStatus.textContent = "Review transcript and click Send.";
      }
    } else if (ev.state === "stopped") {
      voiceStatus.textContent = "Voice stopped.";
      refreshStatus();
    } else if (ev.state === "error") {
      if (ev.text) {
        appendEntry("error", ev.text);
      }
      voiceStatus.textContent = "";
      refreshStatus();
    } else if (ev.state === "idle") {
      if (voiceStatus.textContent !== "Review transcript and click Send.") {
        voiceStatus.textContent = "";
      }
      refreshStatus();
    } else if (ev.state === "speak") {
      refreshStatus();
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
    } else if (ev.kind === "google" || ev.kind === "outlook") {
      if (ev.state === "error" && ev.text) {
        appendEntry("error", ev.text);
      }
      refreshStatus();
    } else if (ev.kind === "voice") {
      handleVoiceEvent(ev);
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

  function startVoice(live) {
    apiFetch("/api/voice/listen", {
      method: "POST",
      body: JSON.stringify({ live: live })
    }).then(function (resp) {
      if (!resp.ok) {
        return resp.json().then(function (err) {
          appendEntry("error", err.error || "Could not start voice listening");
        });
      }
      return refreshStatus();
    });
  }

  taskForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var text = taskInput.value.trim();
    if (!text) {
      return;
    }
    taskInput.value = "";
    voiceStatus.textContent = "";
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

  speakCheckbox.addEventListener("change", function () {
    var desired = speakCheckbox.checked;
    apiFetch("/api/voice/speak", {
      method: "POST",
      body: JSON.stringify({ enabled: desired })
    }).then(function (resp) {
      if (!resp.ok) {
        speakCheckbox.checked = !desired;
        return resp.json().then(function (err) {
          appendEntry("error", err.error || "Could not change spoken replies setting");
        });
      }
      return refreshStatus();
    });
  });

  voiceBtn.addEventListener("click", function () {
    startVoice(false);
  });

  voiceLiveBtn.addEventListener("click", function () {
    startVoice(true);
  });

  voiceStopBtn.addEventListener("click", function () {
    apiFetch("/api/voice/stop", { method: "POST", body: "{}" });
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

  outlookSigninBtn.addEventListener("click", function () {
    apiFetch("/api/outlook/signin", { method: "POST", body: "{}" })
      .then(function (resp) {
        if (!resp.ok) {
          return resp.json().then(function (err) {
            appendEntry("error", err.error || "Outlook sign-in failed");
          });
        }
        return refreshStatus();
      });
  });

  outlookCancelBtn.addEventListener("click", function () {
    apiFetch("/api/outlook/cancel", { method: "POST", body: "{}" });
  });

  outlookSignoutBtn.addEventListener("click", function () {
    apiFetch("/api/outlook/signout", { method: "POST", body: "{}" });
  });

  refreshStatus().then(pollEvents);
})();
