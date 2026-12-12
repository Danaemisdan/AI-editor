package com.slumart.fleetagent

import android.content.Context
import android.media.MediaScannerConnection
import android.os.Build
import android.os.Environment
import android.util.Log
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileOutputStream

class MediaDownloadManager(private val context: Context) {
    companion object {
        private const val TAG = "MediaDownload"
    }

    private val client = OkHttpClient()

    /**
     * Downloads video or image from server URL and triggers Android MediaStore scanning.
     */
    fun downloadAndScan(mediaUrl: String, fileName: String, callback: (File?) -> Unit) {
        val baseDir = context.getExternalFilesDir(Environment.DIRECTORY_MOVIES)
            ?: context.getExternalFilesDir(null)
            ?: File(context.filesDir, "SlumArtMedia")
        val targetDir = File(baseDir, "SlumArt")
        if (!targetDir.exists()) {
            targetDir.mkdirs()
        }

        val destFile = File(targetDir, fileName)

        Thread {
            try {
                Log.i(TAG, "Downloading asset from $mediaUrl to ${destFile.absolutePath}...")
                val request = Request.Builder().url(mediaUrl).build()
                val response = client.newCall(request).execute()

                if (!response.isSuccessful || response.body == null) {
                    Log.e(TAG, "Failed to download asset: ${response.code}")
                    callback(null)
                    return@Thread
                }

                val inputStream = response.body!!.byteStream()
                val outputStream = FileOutputStream(destFile)
                val buffer = ByteArray(8192)
                var bytesRead: Int

                while (inputStream.read(buffer).also { bytesRead = it } != -1) {
                    outputStream.write(buffer, 0, bytesRead)
                }

                outputStream.flush()
                outputStream.close()
                inputStream.close()

                Log.i(TAG, "Download finished (${destFile.length()} bytes). Notifying Android MediaScanner...")

                val mime = if (fileName.endsWith(".jpg") || fileName.endsWith(".jpeg")) {
                    "image/jpeg"
                } else if (fileName.endsWith(".png")) {
                    "image/png"
                } else {
                    "video/mp4"
                }

                try {
                    MediaScannerConnection.scanFile(
                        context,
                        arrayOf(destFile.absolutePath),
                        arrayOf(mime)
                    ) { path, uri ->
                        Log.i(TAG, "MediaScanner indexed: $path -> URI: $uri")
                    }
                } catch (e: Exception) {
                    Log.w(TAG, "MediaScanner error: ${e.message}")
                }

                callback(destFile)

            } catch (e: Exception) {
                Log.e(TAG, "Download error: ${e.message}", e)
                callback(null)
            }
        }.start()
    }
}
