int checks(Panel &p,QString dir){
    QFile log("checks.log");if(!log.open(QIODevice::WriteOnly|QIODevice::Truncate))return 1;
    auto note=[&](QString s){log.write(s.toUtf8()+"\n");log.flush();};
    auto wait=[&](int ms=25){
        QElapsedTimer t;t.start();
        do {QApplication::processEvents();QThread::msleep(3);}while(t.elapsed()<ms || (p.busy && t.elapsed()<10000));
    };
    auto shot=[&](QString name){wait();p.grab().save(name+".png");};
    auto click=[&](QString name){
        wait();
        for(auto b:p.page->findChildren<QPushButton*>())if(b->isVisible() && b->isEnabled() &&
            (b->text()==name || b->text().startsWith(name+"  "))){
            note(name);b->click();wait();return true;
        }
        note("MISSING "+name);shot("failure");return false;
    };
    #define MUST(ok) if(!(ok)){note(QString("Failed at %1").arg(__LINE__));shot("failure");return 1;}
    p.drive=dir+"/usb";QDir().mkpath(p.drive);
    shot("mailbox");
    auto inbox=p.page->findChild<QListWidget*>();
    MUST(inbox && inbox->count()==3)
    auto first=inbox->item(0);
    inbox->setCurrentItem(first);wait();
    MUST(!p.db.rows("Messages").first().toObject()["read"].toBool())
    inbox->itemActivated(first);wait();
    MUST(click("Back") && p.db.rows("Messages").first().toObject()["read"].toBool())
    shot("inbox-read");
    MUST(click("Compose"))
    shot("compose");
    auto edits=p.page->findChildren<QLineEdit*>();
    MUST(edits.size()==3)
    edits[0]->setText("N0ABC"); edits[2]->setText("Field test");
    QFile payload(p.drive+"/field.txt");
    MUST(payload.open(QIODevice::WriteOnly) && payload.write("A test file")==11)
    payload.close();
    MUST(click("Attach") && click("Add file") && click("Files (1)") && click("Back"))
    shot("compose-attached");
    MUST(p.page->findChildren<QLineEdit*>()[2]->text()=="Field test")
    MUST(click("Body keys"))
    shot("keyboard");
    MUST(click("k") && click("Done") && click("Queue in Outbox"))
    MUST(subset(p.db.rows("Messages"),"Outbox").size()==1)
    p.detail(subset(p.db.rows("Messages"),"Outbox").first().toObject());
    MUST(click("Save attachment") && click("Save to USB") && click("Done"))
    QFile saved(p.drive+"/K4-Pat/Attachments/field.txt");
    MUST(saved.open(QIODevice::ReadOnly) && saved.readAll()=="A test file" && click("Back"))
    saved.close();
    MUST(click("Front USB"))
    shot("usb");
    MUST(click("Export All Messages") && click("Done"))
    MUST(click("Manage") && click("Move All Messages to Trash"))
    shot("delete");
    MUST(click("Export First") && click("Export to Front USB") && click("Done"))
    MUST(p.db.rows("Messages").size()==5 && click("Move to Trash"))
    MUST(subset(p.db.rows("Messages"),"Trash").size()==5 && subset(p.db.rows("Messages"),"Outbox").isEmpty())
    MUST(click("Trash") && click("Manage") && click("Empty Trash") && click("Cancel"))
    shot("trash-delete-all");
    MUST(p.db.rows("Messages").size()==5 && click("Delete All") && click("Cancel"))
    MUST(p.db.rows("Messages").size()==5 && click("Delete All") && click("Delete Permanently"))
    MUST(p.db.rows("Messages").isEmpty() && p.db.rows("Logs").size()==1)
    MUST(click("Front USB") && click("Preview Import"))
    shot("import");
    MUST(click("Import All") && subset(p.db.rows("Messages"),"Drafts").size()==2)
    auto restored=subset(p.db.rows("Messages"),"Inbox");
    MUST(restored.first().toObject()["read"].toBool() && !restored.at(1).toObject()["read"].toBool())
    MUST(click("Front USB") && click("Preview Import"))
    MUST(p.page->findChild<QListWidget*>()->count()==0 && click("Cancel"))
    MUST(click("Logs") && click("Front USB") && click("Export All Logs") && click("Done"))
    MUST(click("Manage") && click("Delete All Logs") && click("Delete Permanently"))
    MUST(p.db.rows("Logs").isEmpty() && p.db.rows("Messages").size()==5)
    MUST(click("Front USB") && click("Preview Import"))
    p.page->findChild<QListWidget*>()->setCurrentRow(0);
    MUST(click("Import Selected") && p.db.rows("Logs").size()==1)
    p.detail(p.db.rows("Logs").first().toObject());
    MUST(click("Delete") && click("Delete Permanently") && p.db.rows("Logs").isEmpty())
    MUST(click("Send / Receive"))
    p.page->findChildren<QComboBox*>().first()->setCurrentText("VARA HF");
    p.page->findChildren<QComboBox*>().last()->setCurrentText("20 m");
    shot("gateways");
    for(auto b:p.page->findChildren<QPushButton*>())if(b->text()=="Connect")b->click();
    QApplication::processEvents();
    for(auto b:p.page->findChildren<QPushButton*>())if(b->text()=="Abort")b->click();
    wait();
    auto returned=p.page->findChild<QListWidget*>();
    MUST(!p.busy && p.db.rows("Logs").size()==1 && returned && returned->currentItem())
    MUST(returned->currentItem()->text().contains("N0XYZ") && p.page->findChildren<QComboBox*>().size()==3)
    MUST(p.page->findChildren<QComboBox*>().first()->currentText()=="VARA HF" &&
         p.page->findChildren<QComboBox*>().last()->currentText()=="20 m" && click("Back"))
    p.compose();p.page->findChildren<QLineEdit*>().first()->setText("N0XYZ");
    MUST(click("Queue in Outbox") && click("Send / Receive") && click("Connect"))
    MUST(subset(p.db.rows("Messages"),"Sent").size()==1 && p.db.rows("Logs").size()==2)
    shot("logs");
    p.kind="Messages";p.folder="Sent";p.detail(subset(p.db.rows("Messages"),"Sent").first().toObject());
    MUST(click("Move to Trash") && click("Move to Trash") && subset(p.db.rows("Messages"),"Sent").isEmpty())
    MUST(click("Trash"))
    p.detail(subset(p.db.rows("Messages"),"Trash").first().toObject());
    MUST(click("Restore to Sent") && subset(p.db.rows("Messages"),"Sent").size()==1)
    MUST(click("Manage") && click("Cancel"))
    p.folder="Inbox";p.home();
    MUST(click("Manage") && click("Move Inbox to Trash") && click("Move to Trash"))
    MUST(subset(p.db.rows("Messages"),"Inbox").isEmpty() && !p.db.rows("Messages").isEmpty())
    MUST(click("Trash") && click("Front USB") && click("Export Trash") && click("Done"))
    auto trashed=subset(p.db.rows("Messages"),"Trash");
    MUST(trashed.size()>=2 && str(trashed.first().toObject(),"trashFrom")=="Inbox")
    p.detail(trashed.first().toObject());
    MUST(click("Delete Permanently") && click("Delete Permanently"))
    MUST(subset(p.db.rows("Messages"),"Trash").size()==trashed.size()-1)
    auto keep=p.db.state;
    keep["Messages"]=Store::without(p.db.rows("Messages"),subset(p.db.rows("Messages"),"Trash"));
    MUST(click("Delete All") && click("Export First") && click("Export to Front USB") && click("Done"))
    MUST(!subset(p.db.rows("Messages"),"Trash").isEmpty() && click("Delete Permanently") && p.db.state==keep)
    auto logs=p.db.rows("Logs");
    Obj conflict=logs.first().toObject();conflict["body"]="different";
    MUST(p.db.preview("Logs",Rows{conflict}).conflicts==1)
    MUST(click("Send / Receive"))
    p.page->findChildren<QComboBox*>().first()->setCurrentText("Telnet");
    MUST(p.page->findChild<QListWidget*>()->count()==1 && click("Back"))
    note("PASS");return 0;
}

