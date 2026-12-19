#include <QtCore/QCoreApplication>
#include <QtCore/QPluginLoader>
#include <QtCore/QDebug>
#include <QtCore/QFileInfo>
#include "fnapp.h"
int main(int argc, char **argv) {
    QCoreApplication app(argc,argv);
    qInfo() << app.arguments() << QFileInfo(argv[1]).size();
    QPluginLoader plugin(QString::fromLocal8Bit(argv[1]));
    if (!qobject_cast<K4FnApp *>(plugin.instance())) {
        qWarning() << plugin.errorString();
        return 1;
    }
    qInfo() << "Loaded K4.FnRow.App/1.0";
    return 0;
}
