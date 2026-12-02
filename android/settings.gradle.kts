// 워프레임 도우미 안드로이드 앱 (휴대폰 웹앱 docs/ 를 감싼 앱 + 앱을 닫아도 오는 알림)
// 빌드는 GitHub Actions (.github/workflows/android.yml). 이 폴더에서: gradle assembleRelease
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "wf-helper"
include(":app")
