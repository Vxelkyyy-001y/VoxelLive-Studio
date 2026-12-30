import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val customerProperties = Properties().apply {
    val propertiesFile = rootProject.file("customer.properties")
    if (propertiesFile.isFile) {
        propertiesFile.reader(Charsets.UTF_8).use { load(it) }
    }
}
val customerApplicationId = customerProperties.getProperty("applicationId", "com.voxellive.independent")
val customerApplicationName = customerProperties.getProperty("applicationName", "VoxelLive Ultimate")
val customerVersionName = customerProperties.getProperty("versionName", "4.0.1")
val customerVersionCode = customerProperties.getProperty("versionCode", "401").toIntOrNull() ?: 401

android {
    namespace = "com.voxellive.independent"
    compileSdk = 34

    defaultConfig {
        applicationId = customerApplicationId
        minSdk = 24
        targetSdk = 34
        versionCode = customerVersionCode
        versionName = customerVersionName
        resValue("string", "app_name", customerApplicationName)

        ndk {
            // The supplied Python runtime payload currently contains the arm64 ABI only.
            abiFilters += listOf("arm64-v8a")
        }
    }

    buildFeatures { buildConfig = true }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions { jvmTarget = "17" }

    androidResources { noCompress += listOf("imy") }
}

chaquopy {
    defaultConfig {
        version = "3.14"
        buildPython("python3.14")
    }
}
