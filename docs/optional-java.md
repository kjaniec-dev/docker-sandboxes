# Optional Java project toolchain

Java 25.0.5.1+2 LTS (Temurin), Maven 3.10.3 and Gradle 9.9.4 keep the exact pins
and verified archive SHA-256 values from SBX 0.56. The default development mixin
no longer downloads, exports or declares project Java tooling or Maven/Gradle
runtime egress. Vendor runtimes supplied by official workloads are unchanged.

```bash
codex-sbx                         # no project Java SDK
SBX_JAVA=1 codex-sbx              # JDK, Maven and Gradle
SBX_JAVA=1 claude-sbx
SBX_JAVA=1 SBX_PERSISTENT_CACHE=1 claude-sbx
SBX_JAVA=1 SBX_DOTNET=1 codex-sbx
```

Only values 0 (default) and 1 are accepted. Java uses a separate `-java` sandbox
identity, appended after existing `-ports`, `-cache` and `-dotnet` suffixes.
The project checkout is still shared, so do not edit it concurrently from two
sandbox variants. The environment explicitly selects the project JDK at
`/opt/sbx-java/jdk`; the mixin exports java, javac, jar, keytool, mvn and gradle.
The project JDK receives the native SBX proxy CA in its own truststore.
Maven/Gradle HTTPS destinations move from the common policy into this kit;
the kit adds no host mounts, credential grants or new destinations relative
to the former Java-enabled shared mixin. Existing persistent-cache commands
continue to work with the Java flag; do not persist entire agent homes.

## Junie

The official Junie workload owns its own application JVM. It still needs
the proxy truststore and inherited JVM proxy properties. The Junie-only
`mixins/junie-trust` uses the pinned JDK at build time to create a private
minimal java.base runtime with keytool; it publishes only the small runtime
and truststore, not the SDK, compiler, Maven or Gradle. It does not change PATH,
JAVA_HOME or provider access. The old truststore pathname remains stable so
an existing Junie sandbox does not lose its JVM trust configuration when
launchers are updated. The existing actual Junie MCP initialization smoke
remains mandatory. Junie with SBX_JAVA=1 gets the project SDK as well.

## Existing sandboxes

Existing sandboxes retain their composed image and policy on ordinary launch.
Nothing automatically removes, upgrades or replaces them. After backing up
sandbox-local state, deliberately recreate an old non-Java sandbox using the
native environment removal flow if you want to benefit from the smaller
image and narrower policy. SBX 0.56 retains kit volumes; review them before
a full reset. The Java variant has a new name and does not migrate sessions.

## Acceptance

GitHub-hosted CI builds the separate Java and trust images for ARM64 and AMD64,
checks the pinned archives, verifies Java compilation and checks that the
base mixin does not install the SDK. It cannot prove native SBX composition.

On macOS after green CI, one consolidated targeted session from the PR checkout:

```bash
SBX_PROFILE=personal SBX_JAVA=0 ./tests/smoke.sh codex
SBX_PROFILE=personal SBX_JAVA=1 ./tests/smoke.sh codex
SBX_PROFILE=personal SBX_JAVA=0 ./tests/smoke.sh junie
```

Optional combined feature probe (if not already accepted):
```bash
SBX_PROFILE=personal SBX_JAVA=1 SBX_DOTNET=1 SBX_PERSISTENT_CACHE=1 SBX_AUTO_PORTS=1 ./tests/smoke.sh codex
```

Smoke checks absence of repository-supplied project Java in the default
composition (vendor runtimes are allowed), expected project executable
paths and pinned versions with the flag, Java compile/run, proxy truststore,
and actual Junie gateway initialization. Restart and recreate are exercised.
Maven/Gradle version probes do not prove dependency downloads from all
repositories; authenticated model requests remain separate, opt-in tests.
Native macOS acceptance: PENDING. No automatic merge.
