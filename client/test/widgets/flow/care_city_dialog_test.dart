// Copyright 2026 Oaktreeapps
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//      https://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

// Tests for the dialog that asks which city to search for care in.

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:vitalloop/models/care_place.dart';
import 'package:vitalloop/widgets/flow/care_city_dialog.dart';

import '../../support/test_utils.dart';

void main() {
  setUpTestEnvironment();

  group('the city dialog', () {
    /// Opens the dialog and returns a function that reads what it closed
    /// with. By default [checkCity] knows every city.
    Future<String? Function()> openDialog(
      WidgetTester tester, {
      Future<String?> Function(String city)? checkCity,
    }) async {
      String? result;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => TextButton(
              onPressed: () async => result = await showDialog<String>(
                context: context,
                builder: (_) => CareCityDialog(
                  initialCity: defaultCareCity,
                  checkCity: checkCity ?? (_) async => null,
                ),
              ),
              child: const Text('Open'),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();
      return () => result;
    }

    testWidgets('starts with the default city and returns the typed one', (
      tester,
    ) async {
      final String? Function() result = await openDialog(tester);
      expect(find.widgetWithText(TextField, 'California'), findsOneWidget);

      await tester.enterText(find.byType(TextField), '  Pune ');
      await tester.tap(button('Find care'));
      await tester.pumpAndSettle();
      expect(result(), 'Pune');
      expect(find.byType(CareCityDialog), findsNothing);
    });

    testWidgets('an empty city can\'t be searched', (tester) async {
      await openDialog(tester);
      await tester.enterText(find.byType(TextField), '   ');
      await tester.pump();
      expect(isEnabled(tester, 'Find care'), isFalse);
    });

    testWidgets('a city nobody knows keeps it open, with the reason', (
      tester,
    ) async {
      final checked = <String>[];
      final String? Function() result = await openDialog(
        tester,
        checkCity: (city) async {
          checked.add(city);
          return city == 'Pune' ? null : 'No place called "$city" was found.';
        },
      );
      await tester.enterText(find.byType(TextField), ' Puen ');
      await tester.tap(button('Find care'));
      await tester.pumpAndSettle();
      expect(find.text('No place called "Puen" was found.'), findsOneWidget);
      expect(result(), isNull);

      // Editing takes the reason away; the right city closes the dialog.
      await tester.enterText(find.byType(TextField), 'Pune');
      await tester.pump();
      expect(find.textContaining('No place called'), findsNothing);
      await tester.tap(button('Find care'));
      await tester.pumpAndSettle();
      expect(checked, ['Puen', 'Pune']);
      expect(result(), 'Pune');
      expect(find.byType(CareCityDialog), findsNothing);
    });

    testWidgets('while a city is checked the button is busy, and asks once', (
      tester,
    ) async {
      final answer = Completer<String?>();
      var checks = 0;
      final String? Function() result = await openDialog(
        tester,
        checkCity: (_) {
          checks++;
          return answer.future;
        },
      );
      await tester.tap(button('Find care'));
      await tester.pump();
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      await tester.tap(find.byType(FilledButton));
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pump();
      expect(checks, 1);

      answer.complete(null);
      await tester.pumpAndSettle();
      expect(result(), defaultCareCity);
    });

    testWidgets('dismissed during the check, nothing else is closed', (
      tester,
    ) async {
      final answer = Completer<String?>();
      final String? Function() result = await openDialog(
        tester,
        checkCity: (_) => answer.future,
      );
      await tester.tap(button('Find care'));
      await tester.pump();
      await tester.tapAt(const Offset(4, 4));
      await tester.pump(); // The dialog is on its way out.
      answer.complete(null);
      await tester.pumpAndSettle();
      expect(result(), isNull);
      expect(find.text('Open'), findsOneWidget);
    });
  });
}
