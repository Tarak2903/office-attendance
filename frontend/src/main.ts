import { bootstrapApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { App } from './app/app';

function showMessage(text: string): void {
  const box = document.createElement('p');
  box.className = 'boot-error';
  box.textContent = text;
  document.body.replaceChildren(box);
}

// Anti-clickjacking: S3 website hosting can't send X-Frame-Options / frame-ancestors,
// so refuse to run inside a frame.
if (window.top !== window.self) {
  showMessage('For your security, this app cannot be opened inside another page.');
} else {
  bootstrapApplication(App, appConfig).catch((err) => {
    console.error(err);
    showMessage('The app could not start. Please refresh the page or try again later.');
  });
}
