AnimeArchive: Technical Feasibility Assessment

1. Overall Feasibility

Overall feasibility: 8/10

AnimeArchive is highly feasible as a private collaborative application for two users. The proposed technology stack is mature, the architecture is reasonable, and an initial version can be built without expensive infrastructure.

This rating represents an engineering assessment, not a measured probability of project success.

Component Feasibility

Component| Feasibility| Assessment
Nuxt 4 frontend| 9/10| Mature ecosystem and suitable for the gallery experience
Django + Django REST Framework| 9/10| Well suited for APIs, authentication and storage orchestration
Neon PostgreSQL| 9/10| Suitable for shared metadata and relational data
Backblaze B2 integration| 9/10| S3-compatible API simplifies integration
Google Drive integration| 7/10| OAuth scopes, permissions and API policies require attention
Unified gallery across accounts| 9/10| Straightforward with provider-independent metadata
Automated backups| 7/10| Requires durable background jobs and verification
Free or near-zero-cost operation| 6/10| Depends on usage, storage and provider limits
Wasmer hosting| 6/10| Runtime and background worker compatibility must be validated

---

2. Why the Project Is Feasible

The proposed architecture separates application responsibilities clearly.

Technology| Responsibility
Nuxt 4| Gallery, search, uploads, user interface
Django + DRF| Authentication, permissions, APIs and storage orchestration
Neon PostgreSQL| Shared metadata database
Backblaze B2| Primary storage for new uploads
Google Drive| Importing and accessing existing screenshot collections
Pillow| Image metadata, thumbnails and image processing
Background worker| Backup, checksum verification and long-running jobs

All these technologies are established tools. The project does not require developing a custom storage engine or database.

3. Major Technical Challenges

Challenge| Difficulty| Why It Matters
Google Drive OAuth| High| Each user must authorize their own account. Scope restrictions and verification requirements need attention.
Multiple storage accounts| Medium| Account ownership, permissions and credential isolation must be reliable.
Duplicate detection| Medium| Identical screenshots may exist in multiple collections or providers.
Backup reliability| High| Upload success does not guarantee that a backup is complete and recoverable.
Wasmer deployment| Medium-High| Django, database connectivity and a separate worker must operate reliably.
Storage costs| Medium| Free allowances, download traffic and API limits can change.

The biggest technical challenge is not displaying images. It is reliably managing files across independent storage providers without losing track of ownership, permissions or backup status.

---

4. Recommended Development Strategy

Phase 1: Build the Foundation

- Implement Django authentication and permissions.
- Configure Neon PostgreSQL.
- Create Anime, Episode, Image and Collection models.
- Connect the Nuxt frontend to real backend APIs.
- Implement basic gallery retrieval and filtering.

Feasibility: Very High

Phase 2: Implement Backblaze B2

- Connect the first B2 account.
- Implement direct browser uploads using presigned URLs.
- Generate thumbnails using Pillow.
- Preserve original images.
- Verify uploads using checksums.

Feasibility: Very High

Phase 3: Integrate Google Drive

- Implement OAuth for both accounts.
- Allow users to select existing folders and files.
- Import file metadata into Neon.
- Detect duplicates.
- Display both libraries in one unified gallery.

Feasibility: High, with API policy considerations

Phase 4: Backup and Recovery

- Implement durable backup jobs.
- Retry failed jobs.
- Verify backup checksums.
- Record backup status.
- Test restoring original images.

Feasibility: High, but requires rigorous testing

Phase 5: Additional Storage Providers

Consider adding:

- MEGA
- Cloudflare R2
- Dropbox

Implement these only after the initial storage integrations are stable.

Feasibility: High with a provider-independent architecture

---

5. Important Architectural Recommendations

5.1 Make Storage Providers Interchangeable

Define a common storage interface with operations such as:

- "upload"
- "download"
- "delete"
- "list"
- "get_metadata"

Keep provider-specific authentication and implementation inside individual adapters.

This makes it possible to add new storage providers without redesigning the application.

5.2 Design Permissions Before Importing Files

Decide whether both users can see everything or whether images and collections have private/shared visibility.

Connecting a storage account must not automatically grant the other user access to its contents.

Each user's OAuth tokens and storage credentials must remain isolated.

5.3 Treat Backup as a Separate Subsystem

- Store backup jobs and verification records in Neon.
- Use a durable background worker.
- Retry failed jobs.
- Verify destination objects using checksums.
- Mark files as backed up only after successful verification.
- Test restoration periodically.

Google Drive's data-use requirements must also be reviewed before replicating Drive-sourced content to another provider.

---

6. Team Feasibility

Two developers can reasonably divide the project.

Responsibility| Developer
Nuxt frontend| You
Application integration| You
Django backend| Your cousin
Database models and APIs| Your cousin
Storage integrations| Shared
Testing and deployment| Shared

This division allows both developers to work independently while coordinating through agreed API contracts and database models.

---

7. Can It Operate Almost Free?

Potentially, yes, for two users with modest usage.

However, costs can arise from:

- Object storage.
- Download and API usage.
- Hosting.
- Background processing.
- Database usage.

Do not assume all services will remain free indefinitely. Verify current provider limits before relying on them.

8. Can It Scale Later?

Yes.

The provider-independent storage abstraction and metadata-based architecture provide room for:

- Additional storage accounts.
- More storage providers.
- More users.
- Larger image collections.
- More advanced search.
- Automated archival and recovery.

The application should not depend on a specific storage provider's object IDs as its permanent image identity.

---

9. Final Verdict

An MVP is very feasible. A reliable, automated, multi-provider archival system is a considerably larger engineering project.

Recommended initial stack:

- Nuxt 4
- Django + Django REST Framework
- Neon PostgreSQL
- Backblaze B2
- Google Drive API
- Pillow
- Separate background worker

Start with Neon, Django, Nuxt and one Backblaze B2 account.

Once uploads, retrieval and recovery work correctly, integrate the second user's accounts and Google Drive imports.

This approach gives you a usable AnimeArchive early without spending weeks building an elaborate storage abstraction before successfully archiving the first screenshot.

Final engineering assessment: 8/10 feasibility.