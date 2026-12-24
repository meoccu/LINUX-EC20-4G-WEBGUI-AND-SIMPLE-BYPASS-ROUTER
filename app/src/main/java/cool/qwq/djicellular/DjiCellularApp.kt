package cool.qwq.djicellular

import android.app.Application
import cool.qwq.djicellular.data.AppDatabase

class DjiCellularApp : Application() {
    lateinit var database: AppDatabase
        private set

    override fun onCreate() {
        super.onCreate()
        database = AppDatabase(this)
    }
}
