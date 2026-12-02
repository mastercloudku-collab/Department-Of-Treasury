package id.biz.mastercloud.sig;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;

public final class MainActivity extends Activity {
    private static final Uri SIG_URL = Uri.parse("https://mastercloud.biz.id/");

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        try {
            Intent openSig = new Intent(Intent.ACTION_VIEW, SIG_URL);
            openSig.addCategory(Intent.CATEGORY_BROWSABLE);
            startActivity(openSig);
            finish();
        } catch (ActivityNotFoundException error) {
            new AlertDialog.Builder(this)
                .setTitle("Buka SIG")
                .setMessage("Pasang atau aktifkan browser untuk membuka mastercloud.biz.id.")
                .setPositiveButton("Tutup", (dialog, button) -> finish())
                .setOnCancelListener(dialog -> finish())
                .show();
        }
    }
}
