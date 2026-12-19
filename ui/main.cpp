#include "panel.h"
#include "checks.h"

int main(int argc,char **argv) {
    QApplication app(argc,argv);
    auto args=app.arguments();
    bool test=args.contains("--check");
    if(test && app.platformName()!="offscreen")return 2;
    QTemporaryDir sandbox;
    QString dir=test?sandbox.path():QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)+"/practice";
    Panel panel(dir,QCoreApplication::applicationDirPath()+"/transfer.py");
    panel.show();
    if(test) return checks(panel,sandbox.path());
    return app.exec();
}
