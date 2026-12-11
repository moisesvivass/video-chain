# 0005: Each person brings their own developer apps; no server, no shared app, no telemetry

**Context.** The repository is meant to be public, and then anyone can clone it: one person, fifty or five hundred. Many
repositories leak credentials, and many tools grow a shared "easy" app that holds everyone's tokens. The
chain must stay as safe for its five-hundredth user as for its first, and it must make the safe path the
easy one rather than rely on people being careful.

**Decision.**
- Each person creates their own developer app on each platform and pastes its client secret into their
  own keyring. The repository holds no client ID, client secret or token of anyone, ever.
- The chain runs only on the person's computer. There is no server of ours, no central database, no
  telemetry and no automatic update: the chain never sends anything anywhere except the platform calls the
  person asked for.
- The chain guards against honest mistakes itself:
  - It refuses a settings file that holds a secret and names the line, never the value.
  - It refuses a settings folder git would track, and `init` writes a `.gitignore` of `*` into it.
  - It checks a pasted secret and keeps it only once the platform has accepted it.
- Changes reach people as tagged releases with a changelog, and security fixes are announced as GitHub
  security advisories.

**Why not one shared app.** A shared app would need its client secret inside the code, which anyone could
copy. It would share one daily quota across every user: YouTube gives one quota per project. Above 100
users it would need Google verification and Meta and TikTok app review. One user's abuse would get the
app banned for everyone. And its owner would be holding everyone's tokens.

**Cost.** Setup is longer: each person spends some minutes per platform in a developer console. The setup
guides and the friendly local app on the roadmap exist to make that bearable. Changing this decision needs
a new record and a full security review.
What each network asks of a shared app is in [going-public.md](../platforms/going-public.md).
