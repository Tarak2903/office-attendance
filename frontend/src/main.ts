import { bootstrapApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { App } from './app/app';

bootstrapApplication(App, appConfig).catch((err) => {
  console.error(err);
  const box = document.createElement('p');
  box.className = 'boot-error';
  box.textContent = 'The app could not start. Please refresh the page or try again later.';
  document.body.replaceChildren(box);
});
