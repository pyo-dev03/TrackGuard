import java.util.Properties

plugins {
    id("com.android.application")
}

// FinalTerm F3 : Firebase(FCM) 설정은 저장소에 넣지 않고 local.properties(커밋 안 됨)에서 읽는다
//   tg.fcm.appId=1:1234567890:android:abcdef   tg.fcm.apiKey=AIza...
//   tg.fcm.projectId=trackguard-xxxx           tg.fcm.senderId=1234567890
// 비어 있으면 푸시만 꺼진 채로 빌드된다.
val localProps = Properties().apply {
    val f = rootProject.file("local.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
fun fcm(key: String): String = localProps.getProperty("tg.fcm.$key", "")

android {
    namespace = "com.example.photoviewer"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.example.photoviewer"
        minSdk = 24
        targetSdk = 36
        versionCode = 2
        versionName = "2.0-finalterm"
        buildConfigField("String", "FCM_APP_ID", "\"${fcm("appId")}\"")
        buildConfigField("String", "FCM_API_KEY", "\"${fcm("apiKey")}\"")
        buildConfigField("String", "FCM_PROJECT_ID", "\"${fcm("projectId")}\"")
        buildConfigField("String", "FCM_SENDER_ID", "\"${fcm("senderId")}\"")
    }

    buildFeatures {
        buildConfig = true
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
}

dependencies {
    implementation("androidx.appcompat:appcompat:1.7.1")
    implementation("androidx.activity:activity:1.10.1")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.recyclerview:recyclerview:1.4.0")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.exifinterface:exifinterface:1.4.1")
    // FinalTerm F3 : 푸시 알림 (google-services 플러그인 없이 BuildConfig 값으로 초기화)
    implementation(platform("com.google.firebase:firebase-bom:34.0.0"))
    implementation("com.google.firebase:firebase-messaging")
}
