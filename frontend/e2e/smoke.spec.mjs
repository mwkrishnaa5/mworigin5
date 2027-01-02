import { test, expect } from '@playwright/test';

const baseURL = 'http://127.0.0.1:5173';

test('public home renders without a browser runtime error', async ({ page }) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(baseURL);
  await expect(page.locator('#root')).not.toBeEmpty();
  await expect(page.locator('body')).toContainText(/MWOrigin|MinuteWay|Discover|Sell/i);
  expect(errors).toEqual([]);
});

test('discover and basket customer routes render', async ({ page }) => {
  for (const route of ['/discover', '/basket']) {
    await page.goto(baseURL + route);
    await expect(page.locator('#root')).not.toBeEmpty();
    await expect(page.locator('body')).not.toContainText('Internal Server Error');
  }
});

test('seller CRM is protected and redirects an anonymous visitor to sign-in', async ({ page }) => {
  await page.goto(baseURL + '/seller/crm');
  await expect(page).toHaveURL(/\/auth(?:\?|$)/);
  await expect(page.locator('#root')).not.toBeEmpty();
});
