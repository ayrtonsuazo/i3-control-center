// Any new tab a page opens (target="_blank") is sent to Chrome and closed here.
browser.webNavigation.onCreatedNavigationTarget.addListener((details) => {
  if (!/^https?:\/\//.test(details.url)) return;
  browser.runtime.sendNativeMessage("gemini_open_url", { url: details.url });
  browser.tabs.remove(details.tabId);
});
