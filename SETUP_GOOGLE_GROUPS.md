# Google Groups Setup Guide

This guide walks you through setting up Google Groups integration for role-based access control in Artemis.

## Prerequisites

- A Google Workspace account (admin access required)
- Access to Google Cloud Console
- A GCP project (can be the same one used for OAuth)

## Step 1: Enable Admin Directory API

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Select your project (create one if needed)
3. Go to **APIs & Services** > **Library**
4. Search for "Admin Directory API"
5. Click on it and click **Enable**

## Step 2: Create a Service Account

1. In Google Cloud Console, go to **APIs & Services** > **Credentials**
2. Click **Create Credentials** > **Service Account**
3. Fill in the details:
   - Service account name: `artemis-groups-api`
   - Service account ID: auto-populated
   - Click **Create and Continue**
4. Grant roles (optional but recommended):
   - Don't add any roles here; we'll use Domain-wide Delegation instead
   - Click **Continue**
5. Click **Done**

## Step 3: Enable Domain-wide Delegation

1. In **APIs & Services** > **Credentials**, find your service account
2. Click on the service account name to open its details
3. Go to the **Details** tab
4. Scroll to **Domain-wide delegation**
5. Click **Edit** and check **Enable Google Workspace Domain-wide Delegation**
6. Fill in:
   - Service account name: `Artemis Groups API` (or your choice)
   - Click **Save**

## Step 4: Create and Download Key

1. On the service account details page, go to the **Keys** tab
2. Click **Add Key** > **Create new key**
3. Select **JSON** and click **Create**
4. A JSON file will download automatically
5. Move this file to your project root and rename it to `google-service-account.json`
6. **Keep this file secure!** Add it to `.gitignore`

## Step 5: Grant API Scopes

1. Go to your Google Workspace Admin Console: [admin.google.com](https://admin.google.com)
2. Go to **Security** > **API Controls** > **Domain-wide delegation**
3. Click **Add new**
4. In the **Client ID** field, paste the **Client ID** from your service account JSON key
   - You can find this in the downloaded JSON file (look for `"client_id"`)
5. In **API scopes**, enter these scopes separated by commas:
   ```
   https://www.googleapis.com/auth/admin.directory.group.readonly,https://www.googleapis.com/auth/admin.directory.group.member.readonly
   ```
6. Click **Authorize**

## Step 6: Configure Environment Variables

1. Copy `.env.example` to `.env`
2. Update the following variables:
   ```bash
   GOOGLE_GROUPS_ENABLED=true
   GOOGLE_SERVICE_ACCOUNT_KEY_PATH=./google-service-account.json
   REQUIRED_ADMIN_GROUPS=admins@company.com,devops@company.com
   REQUIRED_VIEWER_GROUPS=users@company.com
   ```
3. Replace the group emails with your actual Google Groups

## Step 7: Test the Setup

### Create Test Groups (in Admin Console)

1. Go to [admin.google.com](https://admin.google.com)
2. Go to **Groups**
3. Create a new group:
   - Name: `artemis-admins`
   - Email: `artemis-admins@company.com` (or similar)
4. Add test users to the group
5. Create another group for viewers:
   - Name: `artemis-viewers`
   - Email: `artemis-viewers@company.com`

### Start the Backend

```bash
cd backend
python -m uvicorn main:app --reload
```

### Test Login with Groups

1. Navigate to the frontend (http://localhost:5173)
2. Log in with a Google account that's a member of the admin group
3. Check that the role is set to `admin`
4. Check the `/auth/me` endpoint to verify groups are being fetched:
   ```bash
   curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/auth/me
   ```
   You should see:
   ```json
   {
     "email": "user@company.com",
     "role": "admin",
     "groups": ["artemis-admins@company.com"],
     ...
   }
   ```

## Troubleshooting

### "403 Forbidden" when fetching groups

This usually means the service account doesn't have the right permissions. Check:

1. Domain-wide Delegation is enabled on the service account
2. The correct scopes are added in Admin Console:
   - `https://www.googleapis.com/auth/admin.directory.group.readonly`
   - `https://www.googleapis.com/auth/admin.directory.group.member.readonly`
3. The service account has access to your Google Workspace domain

### "User not found in domain"

This means the service account is trying to impersonate a user that doesn't exist. In the code, the service account impersonates the authenticated user's email to access groups. Ensure:

1. The user's email is correct
2. The user exists in your Google Workspace domain
3. Check backend logs for the exact email being used

### Groups not being assigned

1. Verify the group emails in `.env` match exactly (case-insensitive, but check for typos)
2. Verify the user is actually a member of the group in Admin Console
3. Check backend logs for the groups being fetched
4. Temporarily enable debug logging:
   ```python
   # In auth.py, add prints:
   print(f"Fetched groups for {email}: {groups}")
   print(f"Assigned role: {assigned_role}")
   ```

## Security Considerations

1. **Keep the service account key secure**:
   - Never commit it to git (use `.gitignore`)
   - Restrict file permissions: `chmod 600 google-service-account.json`
   - Rotate keys periodically

2. **Use separate service accounts** for dev/prod environments

3. **Monitor API usage**:
   - Check Google Cloud Console for usage metrics
   - Set up quota alerts if needed

4. **Cache group membership** (future enhancement):
   - Currently, groups are fetched on every login
   - Consider caching for 1-4 hours to reduce API calls
   - Implement a refresh endpoint for manual cache invalidation

## References

- [Google Admin Directory API Docs](https://developers.google.com/admin-sdk/directory)
- [Domain-wide Delegation](https://developers.google.com/identity/protocols/oauth2/service-account#delegatingauthority)
- [Google Workspace Groups API](https://developers.google.com/admin-sdk/directory/v1/guides/manage-groups)
