plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// 서명: GitHub Actions 가 저장소 Secrets 로 만든 키 파일 경로·비밀번호를 환경 변수로 넘긴다.
// 업데이트(덮어 설치)하려면 항상 같은 키로 서명해야 한다. 키가 없으면(직접 빌드) 디버그 키로.
val ks = System.getenv("WFH_KEYSTORE")

android {
    namespace = "io.github.issac98.wfhelper"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.issac98.wfhelper"
        minSdk = 26          // 안드로이드 8.0
        targetSdk = 34       // 35 로 올리면 안드로이드 15가 화면을 상태 표시줄 밑까지 늘려서 웹 화면 위쪽이 가려짐
        versionName = "1.4.0"  // 올리면 릴리스의 wf-helper-android-<버전>.apk 이름과 앱의 '새 버전' 안내가 이걸로 맞춰짐
        // 덮어 설치하려면 숫자 버전도 올라가야 해서 versionName 에서 만든다: 1.1.0 → 10100 (1.0.0 = 10000 > 예전 1)
        versionCode = versionName!!.split(".").let { v -> v.getOrElse(0) { "0" }.toInt() * 10000 + v.getOrElse(1) { "0" }.toInt() * 100 + v.getOrElse(2) { "0" }.toInt() }
    }

    signingConfigs {
        if (ks != null) {
            create("release") {
                storeFile = file(ks)
                storePassword = System.getenv("WFH_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("WFH_KEY_ALIAS")
                keyPassword = System.getenv("WFH_KEY_PASSWORD")
                storeType = "pkcs12"
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = if (ks != null) signingConfigs.getByName("release") else signingConfigs.getByName("debug")
        }
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.work:work-runtime-ktx:2.9.1")
}
